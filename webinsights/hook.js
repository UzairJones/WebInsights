// Runs in every page and worker before the website's own scripts, and tells WebInsights what those look up.
// It passes on names, never what is stored or typed. Everything it needs is taken first, because a page can replace any of it.
// Written without newer things such as ?. because the web view of an older phone runs it too.
(() => {
  "use strict";
  const send = self["%NAME%"];
  if (typeof send !== "function") return;
  delete self["%NAME%"];

  const { apply, getOwnPropertyDescriptor: describe, defineProperty: define } = Reflect;
  const free = (method) => (self, ...given) => apply(method, self, given);
  const has = free(Set.prototype.has), add = free(Set.prototype.add), count = free(describe(Set.prototype, "size").get);
  const known = free(WeakMap.prototype.get), keep = free(WeakMap.prototype.set);
  const find = free(RegExp.prototype.exec), cut = free(String.prototype.slice), swap = free(String.prototype.replace), lower = free(String.prototype.toLowerCase);
  const text = JSON.stringify, Trace = Error, Everything = Proxy, Words = String, page = self;
  const here = page.document ? page.location.hostname : "";       // asking a worker this before its script is there crashes Chrome

  // ---------------------------------------------------------------- who asks

  const PLACE = /(?:https?|blob|chrome-extension):[^\s)]+/, LINES = /(?::\d+)+$/;

  function asking() {
    let stack = "";
    try {
      const limit = describe(Trace, "stackTraceLimit"), prepare = describe(Trace, "prepareStackTrace");
      Trace.stackTraceLimit = 14;
      if (prepare) Trace.prepareStackTrace = undefined;
      stack = new Trace().stack;
      if (prepare) define(Trace, "prepareStackTrace", prepare);
      if (limit) define(Trace, "stackTraceLimit", limit);
    } catch { /* a page can lock Error */ }
    const place = typeof stack === "string" ? find(PLACE, stack) : null;
    return place ? cut(swap(place[0], LINES, ""), 0, 300) : "";
  }

  const told = new Set(), asked = { __proto__: null };

  function tell(what, detail = "") {
    const times = asked[what] = (asked[what] || 0) + 1;
    if (times > 300 && times % 50) return;      // some pages ask thousands of times
    const who = asking(), key = what + "\n" + who + "\n" + detail;
    if (count(told) > 3000 || has(told, key)) return;
    add(told, key);
    send(text([what, who, cut(Words(detail), 0, 100), here]));
  }

  // ---------------------------------------------------------------- listening in without being in the way

  const originals = new WeakMap();

  function around(original, before) {
    const wrapped = new Everything(original, {
      apply(target, self, given) {
        try { before(self, given); } catch { /* never the page's problem */ }
        return apply(target, self, given);
      },
    });
    keep(originals, wrapped, original);
    return wrapped;
  }
  // Some pages stop working when a function no longer looks built in
  Function.prototype.toString = (() => {
    const original = Function.prototype.toString;
    const wrapped = new Everything(original, { apply: (target, self, given) => apply(target, (self && typeof self === "function" && known(originals, self)) || self, given) });
    keep(originals, wrapped, original);
    return wrapped;
  })();

  function replace(owner, name, part, before) {
    const found = owner && describe(owner, name);
    if (!found || typeof found[part] !== "function" || !found.configurable) return;
    found[part] = around(found[part], before);
    define(owner, name, found);
  }
  const onCall = (owner, name, before) => replace(owner, name, "value", before);
  const onRead = (owner, name, before) => replace(owner, name, "get", before);
  const onWrite = (owner, name, before) => replace(owner, name, "set", before);
  const of = (kind) => page[kind] && page[kind].prototype;

  // This browser tells websites that a machine is using it, because WebInsights is watching. In a window it is a person,
  // and some websites don't let a machine sign in.
  if ("%PERSON%" && of("Navigator")) {
    const found = describe(of("Navigator"), "webdriver");
    if (found) define(of("Navigator"), "webdriver", { ...found, get: new Everything(found.get, { apply: () => false }) });
  }

  // ---------------------------------------------------------------- facts about the computer

  for (const navigator of [of("Navigator"), of("WorkerNavigator")]) {
    for (const [what, names] of [
      ["browser", ["userAgent", "appVersion", "platform", "vendor"]], ["language", ["language", "languages"]],
      ["processor", ["hardwareConcurrency"]], ["memory", ["deviceMemory"]], ["touch", ["maxTouchPoints"]],
      ["plugins", ["plugins", "mimeTypes"]], ["wish", ["doNotTrack", "globalPrivacyControl"]],
    ]) for (const name of names) onRead(navigator, name, () => tell(what));
    onCall(navigator, "getBattery", () => tell("battery"));
    onCall(navigator, "getInstalledRelatedApps", () => tell("programs"));
  }
  onCall(of("NavigatorUAData"), "getHighEntropyValues", () => tell("version"));
  for (const name of ["effectiveType", "downlink", "rtt", "type"]) onRead(of("NetworkInformation"), name, () => tell("connection"));
  for (const name of ["width", "height", "availWidth", "availHeight", "colorDepth", "pixelDepth", "isExtended"]) onRead(of("Screen"), name, () => tell("screen"));
  onCall(page.Intl && page.Intl.DateTimeFormat && page.Intl.DateTimeFormat.prototype, "resolvedOptions", () => tell("timezone"));
  onCall(Date.prototype, "getTimezoneOffset", () => tell("timezone"));
  onCall(of("MediaDevices"), "enumerateDevices", () => tell("devices"));
  onCall(of("SpeechSynthesis"), "getVoices", () => tell("voices"));
  onCall(of("Keyboard"), "getLayoutMap", () => tell("keyboard"));
  onCall(of("StorageManager"), "estimate", () => tell("disk"));
  onCall(of("RTCPeerConnection"), "createOffer", () => tell("address"));
  onRead(of("Document"), "referrer", () => tell("origin"));
  for (const name of ["canMakePayment", "hasEnrolledInstrument"]) onCall(of("PaymentRequest"), name, () => tell("payment"));

  // The graphics card, by name
  for (const drawing of [of("WebGLRenderingContext"), of("WebGL2RenderingContext")]) onCall(drawing, "getParameter", (_, [wanted]) => { if (wanted === 37445 || wanted === 37446) tell("graphics"); });
  for (const name of ["vendor", "architecture", "device", "description"]) onRead(of("GPUAdapterInfo"), name, () => tell("graphics"));

  // A hidden drawing comes out slightly different on every computer. Text shows that best, so that is what such scripts draw.
  // Counting letters leaves out WordPress, which draws two emoji on every page to see if they work.
  const drawn = new WeakMap(), solid = new WeakMap(), LETTER = /[a-z0-9]/;
  const hidden = (canvas) => canvas && !canvas.isConnected && canvas.width >= 16 && canvas.height >= 16;
  for (const drawing of [of("CanvasRenderingContext2D"), of("OffscreenCanvasRenderingContext2D")]) {
    for (const name of ["fillText", "strokeText"]) onCall(drawing, name, (self, [words]) => {
      let letters = known(drawn, self.canvas);
      if (!letters) keep(drawn, self.canvas, letters = new Set());
      const line = lower(cut(Words(words), 0, 80));
      for (let i = 0; i < line.length; i++) if (find(LETTER, line[i])) add(letters, line[i]);
    });
    onCall(drawing, "getImageData", (self, [, , width, height]) => { if (width * height >= 256) picture(self.canvas); });
    onCall(drawing, "measureText", (self) => font(self.font));
  }
  function picture(canvas) {
    const letters = known(drawn, canvas);
    if (hidden(canvas) && (known(solid, canvas) || (letters && count(letters) >= 7))) tell("drawing");
  }
  for (const canvas of [of("HTMLCanvasElement"), of("OffscreenCanvas")]) {
    onCall(canvas, "getContext", (self, [kind]) => { if (find(/webgl/, Words(kind))) keep(solid, self, true); });
    for (const name of ["toDataURL", "toBlob", "convertToBlob"]) onCall(canvas, name, (self) => picture(self));
  }

  // The same with a sound that is never played
  const tones = new WeakMap();
  for (const name of ["createOscillator", "createDynamicsCompressor"]) onCall(of("BaseAudioContext"), name, (self) => keep(tones, self, true));
  onCall(of("OfflineAudioContext"), "startRendering", (self) => { if (known(tones, self)) tell("sound"); });

  // Measuring the same word in dozens of fonts shows which ones are installed
  const fonts = new Set();
  function font(name) {
    if (!name || count(fonts) > 60) return;
    add(fonts, cut(Words(name), 0, 120));
    if (count(fonts) >= 30) tell("fonts");
  }
  onCall(of("FontFaceSet"), "check", (_, [name]) => font(name));
  for (const name of ["offsetWidth", "offsetHeight"]) onRead(of("HTMLElement"), name, (self) => { if (self.localName === "span" && count(fonts) <= 60) font(self.style.fontFamily); });
  onCall(page, "queryLocalFonts", () => tell("fonts"));

  // ---------------------------------------------------------------- things a browser asks permission for

  const place = page.navigator.geolocation;       // older browsers have no global name for its kind
  for (const name of ["getCurrentPosition", "watchPosition"]) onCall(of("Geolocation") || (place && Object.getPrototypeOf(place)), name, () => tell("location"));
  onCall(of("MediaDevices"), "getUserMedia", (_, [wanted]) => { if (wanted && wanted.video) tell("camera"); if (wanted && wanted.audio) tell("microphone"); });
  onCall(of("MediaDevices"), "getDisplayMedia", () => tell("screenshare"));
  onCall(page.Notification, "requestPermission", () => tell("notifications"));
  onCall(of("PushManager"), "subscribe", () => tell("notifications"));
  for (const name of ["read", "readText"]) onCall(of("Clipboard"), name, () => tell("clipboard"));
  for (const kind of ["USB", "Bluetooth", "HID", "Serial"]) for (const name of ["requestDevice", "requestPort"]) onCall(of(kind), name, () => tell("hardware"));
  onCall(page.IdleDetector, "requestPermission", () => tell("idle"));

  // ---------------------------------------------------------------- what it keeps, and reads back

  const NAME = /^\s*([^=;]*)/;
  onRead(of("Document"), "cookie", () => tell("cookies_read"));
  onWrite(of("Document"), "cookie", (_, [line]) => tell("cookies_set", (find(NAME, Words(line)) || [])[1]));
  for (const name of ["get", "getAll"]) onCall(of("CookieStore"), name, () => tell("cookies_read"));
  onCall(of("CookieStore"), "set", (_, [given]) => tell("cookies_set", typeof given === "object" ? given.name : given));
  onCall(of("Storage"), "getItem", () => tell("storage_read"));
  onCall(of("Storage"), "setItem", (_, [name]) => tell("storage_set", name));
  onCall(of("IDBFactory"), "open", () => tell("database"));
  onCall(of("CacheStorage"), "open", () => tell("files"));
  onCall(of("ServiceWorkerContainer"), "register", () => tell("background"));

  // ---------------------------------------------------------------- following the visitor around the page

  const LISTENERS = { __proto__: null, keydown: "typing", keyup: "typing", keypress: "typing", input: "typing", beforeinput: "typing",
    mousemove: "mouse", pointermove: "mouse", touchmove: "mouse", devicemotion: "motion", deviceorientation: "motion", deviceorientationabsolute: "motion" };
  const everywhere = (target) => !target || target === page || (page.document && (target === page.document || target === page.document.body || target === page.document.documentElement));
  onCall(of("EventTarget"), "addEventListener", (self, [kind]) => {
    const what = typeof kind === "string" ? LISTENERS[kind] : undefined;
    if (what && everywhere(self)) tell(what);
    else if (what === "typing" || kind === "change" || kind === "blur") {
      const field = self && self.localName;
      if (field === "input" || field === "textarea") tell("fields");
    }
  });
})();
