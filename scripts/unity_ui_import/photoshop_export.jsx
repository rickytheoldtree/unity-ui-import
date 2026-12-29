#target photoshop
/*PLAN*/

(function () {
    var originalDialogs = app.displayDialogs;
    var originalUnits = app.preferences.rulerUnits;
    var source = null, work = null, raster = null, ownsSource = false;
    var originalDocument = app.documents.length ? app.activeDocument : null;
    function quote(text) {
        return '"' + String(text).replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\r/g, "\\r").replace(/\n/g, "\\n") + '"';
    }
    function stringify(value) {
        if (value === null) return "null";
        if (typeof value === "string") return quote(value);
        if (typeof value === "number" || typeof value === "boolean") return String(value);
        var parts = [], key;
        if (value instanceof Array) {
            for (key = 0; key < value.length; key++) parts.push(stringify(value[key]));
            return "[" + parts.join(",") + "]";
        }
        for (key in value) if (value.hasOwnProperty(key)) parts.push(quote(key) + ":" + stringify(value[key]));
        return "{" + parts.join(",") + "}";
    }
    // One DOM pass per document; per-sprite visibility then runs on cached IDs only.
    function index(container, parentKey, tree) {
        var ids = [];
        for (var i = 0; i < container.layers.length; i++) {
            var layer = container.layers[i], key = String(layer.id);
            ids.push(key);
            tree.parent[key] = parentKey;
            tree.initial[key] = layer.visible;
            if (layer.typename === "LayerSet") index(layer, key, tree);
        }
        tree.children[parentKey] = ids;
        return tree;
    }
    // Action Manager toggles a whole batch in one call, far faster than DOM layer.visible.
    function setVisible(ids, visible) {
        if (!ids.length) return;
        var list = new ActionList();
        for (var i = 0; i < ids.length; i++) {
            var reference = new ActionReference();
            reference.putIdentifier(charIDToTypeID("Lyr "), ids[i]);
            list.putReference(reference);
        }
        var descriptor = new ActionDescriptor();
        descriptor.putList(charIDToTypeID("null"), list);
        executeAction(charIDToTypeID(visible ? "Shw " : "Hd  "), descriptor, DialogModes.NO);
    }
    // Shows or hides all layer styles of the given groups, for children rendered without their group's style.
    // Photoshop only toggles the styles of the target layer, so each group is selected first.
    function setEffects(ids, visible) {
        for (var i = 0; ids && i < ids.length; i++) {
            var layer = new ActionReference();
            layer.putIdentifier(charIDToTypeID("Lyr "), ids[i]);
            var select = new ActionDescriptor();
            select.putReference(charIDToTypeID("null"), layer);
            select.putBoolean(charIDToTypeID("MkVs"), false);
            executeAction(charIDToTypeID("slct"), select, DialogModes.NO);
            var reference = new ActionReference();
            reference.putClass(charIDToTypeID("Lefx"));
            reference.putEnumerated(charIDToTypeID("Lyr "), charIDToTypeID("Ordn"), charIDToTypeID("Trgt"));
            var list = new ActionList();
            list.putReference(reference);
            var descriptor = new ActionDescriptor();
            descriptor.putList(charIDToTypeID("null"), list);
            executeAction(charIDToTypeID(visible ? "Shw " : "Hd  "), descriptor, DialogModes.NO);
        }
    }
    // Document data such as an animation timeline makes Photoshop refuse PNG ("Save" parameters invalid),
    // and duplicate() copies it, so the rendered layer moves into a new document that holds only its pixels.
    function bare(document) {
        var copy = app.documents.add(document.width, document.height, document.resolution, document.name,
            NewDocumentMode.RGB, DocumentFill.TRANSPARENT, 1, BitsPerChannelType.EIGHT, "sRGB IEC61966-2.1");
        try {
            app.activeDocument = document;
            document.activeLayer.duplicate(copy, ElementPlacement.PLACEATBEGINNING);
            app.activeDocument = copy;
            copy.layers[copy.layers.length - 1].remove();
        } catch (error) { copy.close(SaveOptions.DONOTSAVECHANGES); throw error; }
        document.close(SaveOptions.DONOTSAVECHANGES);
        return copy;
    }
    function normalize(path) { return String(path).replace(/\\/g, "/").toLowerCase(); }
    try {
        app.displayDialogs = DialogModes.NO;
        app.preferences.rulerUnits = Units.PIXELS;
        var input = new File(plan.source);
        if (!input.exists || input.length !== plan.sourceBytes) throw new Error("Source PSD has changed. Export the layout again.");
        var tree = null, state = {}, touched = {};
        var currentPath = null;
        var exported = [];
        for (var n = 0; n < plan.nodes.length; n++) {
            var item = plan.nodes[n];
            var documentPath = item.sourceDocument || plan.source;
            if (currentPath !== documentPath) {
                if (work) { work.close(SaveOptions.DONOTSAVECHANGES); work = null; }
                source = null;
                ownsSource = false;
                var documentFile = new File(documentPath);
                for (var d = 0; d < app.documents.length; d++) {
                    try { if (normalize(app.documents[d].fullName.fsName) === normalize(documentFile.fsName)) source = app.documents[d]; } catch (ignored) {}
                }
                if (source && !source.saved) throw new Error("Save your PSD changes before exporting.");
                if (!source) { source = app.open(documentFile); ownsSource = true; }
                work = source.duplicate("UI Import Native Export", false);
                if (ownsSource) { source.close(SaveOptions.DONOTSAVECHANGES); source = null; ownsSource = false; }
                // The page may be exported in another state than the one saved in the PSD. Switch before indexing:
                // Photoshop reports every layer inside a hidden group as not visible, whatever its own switch says.
                app.activeDocument = work;
                if (documentPath === plan.source) for (var switched in plan.visibility)
                    if (plan.visibility.hasOwnProperty(switched)) setVisible([Number(switched)], plan.visibility[switched]);
                tree = index(work, "", {parent: {}, initial: {}, children: {}});
                state = {}; touched = {};
                for (var key in tree.initial) if (tree.initial.hasOwnProperty(key)) state[key] = tree.initial[key];
                currentPath = documentPath;
            }
            app.activeDocument = work;
            // Isolate the target: hide siblings along its ancestor chain, keeping its own clip layers.
            var desired = {};
            if (item.sourceLayerId >= 0) {
                var targetKey = String(item.sourceLayerId);
                if (!tree.parent.hasOwnProperty(targetKey)) throw new Error("Cannot find PSD layer ID: " + item.sourceLayerId);
                var clips = {};
                for (var c = 0; item.sourceClipLayerIds && c < item.sourceClipLayerIds.length; c++) clips[String(item.sourceClipLayerIds[c])] = true;
                var branch = targetKey;
                while (true) {
                    var parentKey = tree.parent[branch], siblings = tree.children[parentKey];
                    for (var s = 0; s < siblings.length; s++)
                        if (siblings[s] !== branch && !(branch === targetKey && clips[siblings[s]])) desired[siblings[s]] = false;
                    desired[branch] = true;
                    if (parentKey === "") break;
                    branch = parentKey;
                }
            }
            for (var u = 0; item.hideLayerIds && u < item.hideLayerIds.length; u++) desired[String(item.hideLayerIds[u])] = false;
            // Only layers whose state differs from the previous sprite are toggled.
            var next = {}, show = [], hide = [], id;
            for (id in touched) if (touched.hasOwnProperty(id)) next[id] = tree.initial[id];
            for (id in desired) if (desired.hasOwnProperty(id)) next[id] = desired[id];
            for (id in next) if (next.hasOwnProperty(id) && state[id] !== next[id]) {
                (next[id] ? show : hide).push(Number(id));
                state[id] = next[id];
            }
            setVisible(hide, false);
            setVisible(show, true);
            touched = desired;
            setEffects(item.hideEffectsOf, false);
            try { raster = work.duplicate("UI Import " + item.id, true); }
            finally { app.activeDocument = work; setEffects(item.hideEffectsOf, true); }
            app.activeDocument = raster;
            if (raster.mode !== DocumentMode.RGB) raster.changeMode(ChangeMode.RGB);
            if (raster.bitsPerChannel !== BitsPerChannelType.EIGHT) raster.bitsPerChannel = BitsPerChannelType.EIGHT;
            var profile = "";
            try { profile = raster.colorProfileName; } catch (untagged) {}
            if (profile !== "sRGB IEC61966-2.1") raster.convertProfile("sRGB IEC61966-2.1", Intent.RELATIVECOLORIMETRIC, true, false);
            var bounds = raster.activeLayer.bounds;
            var left = Math.max(0, Math.floor(bounds[0].as("px")));
            var top = Math.max(0, Math.floor(bounds[1].as("px")));
            var right = Math.min(item.sourceCanvas ? item.sourceCanvas[0] : plan.width, Math.ceil(bounds[2].as("px")));
            var bottom = Math.min(item.sourceCanvas ? item.sourceCanvas[1] : plan.height, Math.ceil(bounds[3].as("px")));
            if (right <= left || bottom <= top) throw new Error("Empty rendered layer: " + item.id);
            raster.crop([new UnitValue(left, "px"), new UnitValue(top, "px"), new UnitValue(right, "px"), new UnitValue(bottom, "px")]);
            var options = new PNGSaveOptions();
            options.interlaced = false;
            // The exporter re-encodes every sprite, so Photoshop's slow maximum compression is wasted.
            try { options.compression = 1; } catch (unsupported) {}
            var png = new File(plan.destination + "/img_" + item.id + ".png");
            try { raster.saveAs(png, options, true, Extension.LOWERCASE); }
            catch (refused) { raster = bare(raster); raster.saveAs(png, options, true, Extension.LOWERCASE); }
            exported.push({id: item.id, rect: {x: left, y: top, width: right - left, height: bottom - top}});
            raster.close(SaveOptions.DONOTSAVECHANGES); raster = null;
        }
        var result = new File(plan.destination + "/result.json");
        result.encoding = "UTF8";
        if (!result.open("w")) throw new Error("Cannot write native result.");
        result.write(stringify({documentId: plan.documentId, sourceSha256: plan.sourceSha256, jobId: plan.jobId, nodes: exported}));
        result.close();
        if (!plan.quiet) alert("Native export finished. Run finalize-photoshop to merge the result.");
    } catch (error) {
        if (!plan.quiet) alert("Native export failed: " + error.message);
        throw error;
    } finally {
        if (raster) raster.close(SaveOptions.DONOTSAVECHANGES);
        if (work) work.close(SaveOptions.DONOTSAVECHANGES);
        if (ownsSource && source) source.close(SaveOptions.DONOTSAVECHANGES);
        app.displayDialogs = originalDialogs;
        app.preferences.rulerUnits = originalUnits;
        if (originalDocument) { try { app.activeDocument = originalDocument; } catch (ignoredRestore) {} }
    }
}());
