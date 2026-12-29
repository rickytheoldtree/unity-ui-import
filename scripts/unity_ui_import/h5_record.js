// Runs first in every document of the page. Replaces the clock so that time moves only when the exporter steps it,
// and records which image every canvas draw used, where, and how DOM images move.
(() => {
  const real = {Date, setTimeout: window.setTimeout.bind(window)};
  let now = 0, serial = 0;
  const frames = new Map(), timers = new Map(), started = new WeakMap();

  // --- clock ---
  performance.now = () => now;
  const epoch = 1700000000000;
  window.Date = class extends real.Date {
    constructor(...args) { args.length ? super(...args) : super(epoch + now); }
    static now() { return epoch + now; }
  };
  Object.defineProperty(Event.prototype, 'timeStamp', {get: () => now});
  Object.defineProperty(DocumentTimeline.prototype, 'currentTime', {get: () => now});
  window.requestAnimationFrame = callback => { frames.set(++serial, callback); return serial; };
  window.cancelAnimationFrame = id => frames.delete(id);
  const timer = repeat => (callback, delay = 0, ...args) => {
    const every = Math.max(repeat ? 1 : 0, +delay || 0);
    timers.set(++serial, {due: now + every, every: repeat ? every : null, run: typeof callback === 'function' ? () => callback(...args) : () => (0, eval)(callback)});
    return serial;
  };
  window.setTimeout = timer(false);
  window.setInterval = timer(true);
  window.clearTimeout = window.clearInterval = id => { timers.delete(id); };
  window.requestIdleCallback = callback => window.setTimeout(() => callback({didTimeout: false, timeRemaining: () => 10}));
  window.cancelIdleCallback = window.clearTimeout;
  let seed = 1;
  Math.random = () => { seed = seed * 16807 % 2147483647; return (seed - 1) / 2147483646; };

  const guarded = run => { try { run(); } catch (error) { real.setTimeout(() => { throw error; }); } };
  function runTimers(until) {
    for (let count = 0; count < 10000; count++) {
      let next = null;
      for (const [id, item] of timers) if (item.due <= until && (!next || item.due < next[1].due)) next = [id, item];
      if (!next) return;
      const [id, item] = next;
      if (item.every === null) timers.delete(id); else item.due += item.every;
      now = Math.max(now, item.due - (item.every || 0));
      guarded(item.run);
    }
  }

  // --- CSS and Web Animations ---
  const css = [];
  function moveAnimations() {
    for (const animation of document.getAnimations()) {
      if (!started.has(animation)) {
        started.set(animation, now);
        const effect = animation.effect;
        if (effect && css.length < 500) css.push({
          layer: elementId(effect.target), name: animation.animationName || animation.transitionProperty || animation.id || '', at: now,
          timing: effect.getTiming(), keyframes: effect.getKeyframes().map(({computedOffset, composite, ...frame}) => ({...frame, offset: computedOffset})),
        });
      }
      try {
        const time = now - started.get(animation), end = animation.effect.getComputedTiming().endTime;
        // finish() also fires the events that page code may be waiting for.
        if (time >= end && Number.isFinite(end)) animation.finish(); else { animation.pause(); animation.currentTime = time; }
      } catch (error) {}
    }
  }

  // --- pictures and canvases ---
  const things = [], ids = new Map();
  function idOf(thing) {
    if (!ids.has(thing)) {
      ids.set(thing, things.length);
      things.push({ref: thing, kind: thing.constructor.name, drawn: 0, codeDrawn: {}});
    }
    return ids.get(thing);
  }
  const sizeOf = thing => [thing.naturalWidth || thing.videoWidth || thing.width || 0, thing.naturalHeight || thing.videoHeight || thing.height || 0];
  let log = null;
  const texts = new Map(), state = new WeakMap();
  const contexts = [CanvasRenderingContext2D, window.OffscreenCanvasRenderingContext2D].filter(Boolean).map(type => type.prototype);
  const originalDraw = new Map(contexts.map(type => [type, type.drawImage]));
  const clipOf = context => { if (!state.has(context)) state.set(context, {clip: false, saved: []}); return state.get(context); };
  const wrap = (type, name, before) => { const original = type[name]; type[name] = function (...args) { before.call(this, ...args); return original.apply(this, args); }; };
  for (const type of contexts) {
    wrap(type, 'save', function () { const s = clipOf(this); s.saved.push(s.clip); });
    wrap(type, 'restore', function () { const s = clipOf(this); if (s.saved.length) s.clip = s.saved.pop(); });
    wrap(type, 'clip', function () { clipOf(this).clip = true; });
    wrap(type, 'clearRect', function (x, y, width, height) {
      const m = this.getTransform();
      if (log && Math.abs(width * height * (m.a * m.d - m.b * m.c)) >= this.canvas.width * this.canvas.height * 0.98) log.push([idOf(this.canvas)]);
    });
    wrap(type, 'drawImage', function (image, ...args) {
      const source = idOf(image), target = idOf(this.canvas), m = this.getTransform();
      if (!log || log.length > 5000) return;
      const [width, height] = sizeOf(image);
      const from = args.length === 8 ? args.slice(0, 4) : [0, 0, width, height];
      const to = args.length === 8 ? args.slice(4) : args.length === 4 ? args : [args[0], args[1], width, height];
      log.push([target, source, from, to, [m.a, m.b, m.c, m.d, m.e, m.f], this.globalAlpha, this.globalCompositeOperation, clipOf(this).clip ? 1 : 0,
                (this.filter && this.filter !== 'none') || (this.shadowBlur && !/, 0\)$/.test(this.shadowColor)) ? 1 : 0]);
      things[source].drawn++;
    });
    for (const name of ['fill', 'stroke', 'fillRect', 'strokeRect', 'fillText', 'strokeText', 'putImageData'])
      wrap(type, name, function (...args) {
        if (!log) return;
        const count = things[idOf(this.canvas)].codeDrawn;
        count[name] = (count[name] || 0) + 1;
        if (/Text/.test(name) && texts.size < 200) texts.set(args[0] + '|' + this.font, {text: String(args[0]), font: this.font, color: String(this.fillStyle)});
      });
  }
  // Resizing a canvas clears it.
  for (const side of ['width', 'height']) {
    const own = Object.getOwnPropertyDescriptor(HTMLCanvasElement.prototype, side);
    Object.defineProperty(HTMLCanvasElement.prototype, side, {...own, set(value) { own.set.call(this, value); if (log && ids.has(this)) log.push([idOf(this)]); }});
  }
  let webgl = 0;
  for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext].filter(Boolean))
    for (const name of ['texImage2D', 'texSubImage2D'])
      wrap(type.prototype, name, function (...args) {
        webgl++;
        const image = args[args.length - 1];
        if (image instanceof HTMLImageElement || image instanceof HTMLCanvasElement || image instanceof ImageBitmap) things[idOf(image)].texture = true;
      });

  // --- DOM layers ---
  const elements = [], elementIds = new Map();
  function elementId(element) {
    if (!element) return null;
    if (!elementIds.has(element)) { elementIds.set(element, elements.length); elements.push(element); }
    return elementIds.get(element);
  }
  const backgroundOf = style => (style.backgroundImage.match(/url\("([^]*?)"\)/) || [])[1];
  function findLayers() {
    if (!document.body) return;
    for (const element of document.body.querySelectorAll('*')) {
      if (elements.length >= 600) break;
      if (element instanceof HTMLImageElement || element instanceof HTMLCanvasElement || element.tagName === 'svg' || element.tagName === 'image'
          || element instanceof HTMLVideoElement || backgroundOf(getComputedStyle(element))) elementId(element);
    }
  }
  const linear = value => { if (!value || value === 'none') return null; const m = new DOMMatrixReadOnly(value); return [m.a, m.b, m.c, m.d]; };
  const times = (p, q) => [p[0] * q[0] + p[2] * q[1], p[1] * q[0] + p[3] * q[1], p[0] * q[2] + p[2] * q[3], p[1] * q[2] + p[3] * q[3]];
  function ownLinear(style) {
    let m = [1, 0, 0, 1];
    if (style.rotate && style.rotate !== 'none') { const a = parseFloat(style.rotate) * Math.PI / 180; m = times(m, [Math.cos(a), Math.sin(a), -Math.sin(a), Math.cos(a)]); }
    if (style.scale && style.scale !== 'none') { const [x, y = x] = style.scale.split(' ').map(Number); m = times(m, [x, 0, 0, y]); }
    const transform = linear(style.transform);
    return transform ? times(m, transform) : m;
  }
  // The centre of the bounding box is the centre of the transformed element, whatever its transform origin is.
  function placeLayers() {
    const cache = new Map();
    const inherited = element => {
      if (!element || element === document.documentElement) return {m: [1, 0, 0, 1], opacity: 1, shown: true};
      if (!cache.has(element)) {
        const style = getComputedStyle(element), above = inherited(element.parentElement);
        cache.set(element, {m: times(above.m, ownLinear(style)), opacity: above.opacity * +style.opacity, shown: above.shown && style.display !== 'none', style});
      }
      return cache.get(element);
    };
    return elements.map(element => {
      if (!element.isConnected) return null;
      const place = inherited(element), box = element.getBoundingClientRect();
      if (!place.shown || !place.style || place.style.visibility === 'hidden' || !(box.width || box.height)) return null;
      const width = element.offsetWidth || parseFloat(place.style.width) || box.width, height = element.offsetHeight || parseFloat(place.style.height) || box.height;
      return [box.x + box.width / 2, box.y + box.height / 2, width, height, ...place.m, place.opacity];
    });
  }

  // Back-to-front rank of every element, by the CSS painting rules: z-index within its stacking context, then document order.
  function paintOrder() {
    const index = new Map([...document.querySelectorAll('*')].map((element, number) => [element, number]));
    const paths = elements.map(element => {
      const path = [];
      for (let own = element; own && own !== document.documentElement; own = own.parentElement) {
        const style = getComputedStyle(own), z = parseInt(style.zIndex);
        const raised = style.position !== 'static' || !isNaN(z) || +style.opacity < 1 || style.transform !== 'none';
        if (raised || own === element) path.unshift([raised ? z || 0 : -0.5, index.get(own) ?? 0]);
      }
      return path;
    });
    const compare = (a, b) => {
      for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i][1] !== b[i][1]) return a[i][0] - b[i][0] || a[i][1] - b[i][1];
      return a.length - b.length;
    };
    const rank = [];
    paths.map((path, id) => id).sort((a, b) => compare(paths[a], paths[b])).forEach((id, place) => { rank[id] = place; });
    return rank;
  }

  // --- used by the exporter ---
  const round = value => typeof value === 'number' ? +value.toFixed(4) : Array.isArray(value) ? value.map(round) : value;
  const toBase64 = blob => new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(',')[1]); reader.onerror = reject; reader.readAsDataURL(blob); });
  function drawn(thing) {
    const [width, height] = sizeOf(thing), canvas = document.createElement('canvas');
    canvas.width = width; canvas.height = height;
    originalDraw.get(CanvasRenderingContext2D.prototype).call(canvas.getContext('2d'), thing, 0, 0);
    return canvas.toDataURL('image/png').split(',')[1];
  }
  window.__uiImport = {
    ready: () => document.readyState === 'complete' && [...document.images].every(image => image.complete) && document.fonts.status === 'loaded',
    step(time, record) {
      runTimers(time);
      now = time;
      if (record) log = [];
      const due = [...frames.values()];
      frames.clear();
      for (const callback of due) guarded(() => callback(now));
      moveAnimations();
      const draws = log;
      log = null;
      if (!record) return null;
      findLayers();
      return JSON.stringify({draws: round(draws), layers: round(placeLayers())});
    },
    // How much of a canvas its image draws alone explain: what differs was drawn by code, or cut by a clip.
    replay(draws, target) {
      const canvas = things[target].ref, size = [canvas.width, canvas.height];
      if (!size[0] || !size[1]) return null;
      const copy = document.createElement('canvas');
      [copy.width, copy.height] = size;
      const context = copy.getContext('2d', {willReadFrequently: true}), draw = originalDraw.get(CanvasRenderingContext2D.prototype);
      const start = draws.findLastIndex(entry => entry.length === 1 && entry[0] === target);
      for (const [to, source, from, box, m, alpha, blend] of draws.slice(start + 1)) {
        if (to !== target || source === undefined) continue;
        context.setTransform(...m); context.globalAlpha = alpha; context.globalCompositeOperation = blend;
        try { draw.call(context, things[source].ref, ...from, ...box); } catch (error) {}
      }
      const probe = document.createElement('canvas');
      [probe.width, probe.height] = size;
      const other = probe.getContext('2d', {willReadFrequently: true});
      draw.call(other, canvas, 0, 0);
      const a = other.getImageData(0, 0, ...size).data, b = context.getImageData(0, 0, ...size).data;
      let different = 0, painted = 0;
      for (let i = 0; i < a.length; i += 4) {
        const p = a[i + 3] / 255, q = b[i + 3] / 255;
        if (p < 0.03 && q < 0.03) continue;
        painted++;
        if (Math.abs(a[i] * p - b[i] * q) > 16 || Math.abs(a[i + 1] * p - b[i + 1] * q) > 16 || Math.abs(a[i + 2] * p - b[i + 2] * q) > 16 || Math.abs(p - q) > 0.06) different++;
      }
      return painted ? different / painted : 0;
    },
    // Where to press for a selector or for the text on a button; an element inside a sandboxed frame is pressed from within.
    press(target) {
      let element = null;
      try { element = document.querySelector(target); } catch (error) {}
      element ??= [...document.querySelectorAll('body *')].filter(own => own.textContent.trim() === target).pop();
      if (!element) return null;
      const box = element.getBoundingClientRect(), point = [box.x + box.width / 2, box.y + box.height / 2];
      if (window === window.top) return point;
      const options = {bubbles: true, cancelable: true, clientX: point[0], clientY: point[1], view: window};
      for (const name of ['pointerdown', 'mousedown', 'pointerup', 'mouseup']) element.dispatchEvent(new (name.startsWith('p') ? PointerEvent : MouseEvent)(name, options));
      element.click();
      return true;
    },
    summary() {
      const describe = element => ({tag: element.tagName.toLowerCase(), id: element.id || '', class: String(element.className.baseVal ?? element.className ?? ''),
                                    alt: element.alt || element.getAttribute('aria-label') || ''});
      // First the elements: each picture among them is registered as a thing here.
      const order = paintOrder(), layers = elements.map((element, id) => {
        const style = getComputedStyle(element), background = backgroundOf(style);
        return {...describe(element), z: order[id], blend: style.mixBlendMode, thing: element instanceof HTMLImageElement || element instanceof HTMLCanvasElement ? idOf(element) : null,
                ...(background ? {background: background.slice(0, 5) === 'data:' ? 'data' : background} : {})};
      });
      return JSON.stringify({
        title: document.title, webgl, css, texts: [...texts.values()], elements: layers,
        things: things.map(({ref, ...rest}) => ({...rest, size: sizeOf(ref), ...(ref instanceof Element ? {...describe(ref), layer: elementIds.get(ref) ?? null} : {})})),
      });
    },
    // The file as it was embedded when there is one, else the pixels.
    async picture(id) {
      const thing = things[id].ref;
      if (thing instanceof HTMLImageElement && thing.currentSrc) {
        try { return await toBase64(await (await fetch(thing.currentSrc)).blob()); } catch (error) {}
      }
      try { return drawn(thing); } catch (error) { return null; }
    },
    async background(layer) {
      try { return await toBase64(await (await fetch(backgroundOf(getComputedStyle(elements[layer])))).blob()); } catch (error) { return null; }
    },
    canvases: () => things.map((thing, id) => id).filter(id => things[id].ref instanceof HTMLCanvasElement && things[id].ref.isConnected),
    canvas: id => { try { return drawn(things[id].ref); } catch (error) { return null; } },
  };
})();
