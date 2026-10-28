#target photoshop
/*AUTO_UI_PLAN*/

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
    function walk(container, action) {
        for (var i = 0; i < container.layers.length; i++) {
            var layer = container.layers[i];
            action(layer);
            if (layer.typename === "LayerSet") walk(layer, action);
        }
    }
    function normalize(path) { return String(path).replace(/\\/g, "/").toLowerCase(); }
    try {
        app.displayDialogs = DialogModes.NO;
        app.preferences.rulerUnits = Units.PIXELS;
        var input = new File(plan.source);
        if (!input.exists || input.length !== plan.sourceBytes) throw new Error("Source PSD has changed. Export the layout again.");
        var layers = {}, initialVisibility = {};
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
                work = source.duplicate("AutoUI Native Export", false);
                if (ownsSource) { source.close(SaveOptions.DONOTSAVECHANGES); source = null; ownsSource = false; }
                layers = {}; initialVisibility = {};
                walk(work, function (layer) { layers[String(layer.id)] = layer; initialVisibility[String(layer.id)] = layer.visible; });
                currentPath = documentPath;
            }
            app.activeDocument = work;
            walk(work, function (layer) { layer.visible = initialVisibility[String(layer.id)]; });
            if (item.sourceLayerId >= 0) {
                var target = layers[String(item.sourceLayerId)];
                if (!target) throw new Error("Cannot find PSD layer ID: " + item.sourceLayerId);
                var branch = target;
                while (branch.parent.typename !== "Application") {
                    var parent = branch.parent;
                    for (var s = 0; s < parent.layers.length; s++) {
                        var sibling = parent.layers[s];
                        var keepClip = false;
                        if (branch.id === target.id && item.sourceClipLayerIds)
                            for (var c = 0; c < item.sourceClipLayerIds.length; c++)
                                if (sibling.id === item.sourceClipLayerIds[c]) keepClip = true;
                        if (sibling.id !== branch.id && !keepClip) sibling.visible = false;
                    }
                    branch.visible = true;
                    if (parent.typename === "Document") break;
                    branch = parent;
                }
            }
            raster = work.duplicate("AutoUI " + item.id, true);
            if (raster.mode !== DocumentMode.RGB) raster.changeMode(ChangeMode.RGB);
            raster.bitsPerChannel = BitsPerChannelType.EIGHT;
            raster.convertProfile("sRGB IEC61966-2.1", Intent.RELATIVECOLORIMETRIC, true, false);
            var bounds = raster.activeLayer.bounds;
            var left = Math.max(0, Math.floor(bounds[0].as("px")));
            var top = Math.max(0, Math.floor(bounds[1].as("px")));
            var right = Math.min(item.sourceCanvas ? item.sourceCanvas[0] : plan.width, Math.ceil(bounds[2].as("px")));
            var bottom = Math.min(item.sourceCanvas ? item.sourceCanvas[1] : plan.height, Math.ceil(bounds[3].as("px")));
            if (right <= left || bottom <= top) throw new Error("Empty rendered layer: " + item.id);
            raster.crop([new UnitValue(left, "px"), new UnitValue(top, "px"), new UnitValue(right, "px"), new UnitValue(bottom, "px")]);
            var options = new PNGSaveOptions();
            options.interlaced = false;
            raster.saveAs(new File(plan.destination + "/img_" + item.id + ".png"), options, true, Extension.LOWERCASE);
            exported.push({id: item.id, rect: {x: left, y: top, width: right - left, height: bottom - top}});
            raster.close(SaveOptions.DONOTSAVECHANGES); raster = null;
        }
        var result = new File(plan.destination + "/result.json");
        result.encoding = "UTF8";
        if (!result.open("w")) throw new Error("Cannot write native result.");
        result.write(stringify({documentId: plan.documentId, sourceSha256: plan.sourceSha256, jobId: plan.jobId, nodes: exported}));
        result.close();
        if (!plan.quiet) alert("Auto UI: Native export finished. Return to Auto UI and finalize the Photoshop result.");
    } catch (error) {
        if (!plan.quiet) alert("Auto UI native export failed: " + error.message);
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
