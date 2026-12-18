const { JSDOM, ResourceLoader, VirtualConsole } = require("jsdom");

const url = process.argv[2];
const limit = parseInt(process.argv[3] || "20000", 10);
const quiet = parseInt(process.argv[4] || "1500", 10);
const agent = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0";
const skip = /\.(?:png|jpe?g|gif|webp|avif|svg|ico|woff2?|ttf|otf|mp4|webm|m3u8|mp3|ogg)(?:[?#]|$)/i;

class Loader extends ResourceLoader {
  fetch(target, options) {
    if (!/^https?:/i.test(target) || skip.test(target)) return null;
    return super.fetch(target, options);
  }
}

let pending = 0;
let lastActivity = Date.now();
const touch = () => { lastActivity = Date.now(); };

function prepare(window) {
  const nativeFetch = globalThis.fetch;
  window.fetch = (input, init) => {
    let target = typeof input === "string" ? input : input && input.url ? input.url : String(input);
    target = new URL(target, window.location.href).href;
    if (!/^https?:/i.test(target)) return Promise.reject(new TypeError("blocked"));
    pending++;
    touch();
    const headers = Object.assign({ "User-Agent": agent }, init && init.headers);
    return nativeFetch(target, Object.assign({}, init, { headers })).finally(() => { pending--; touch(); });
  };
  const open = window.XMLHttpRequest.prototype.send;
  window.XMLHttpRequest.prototype.send = function (...args) {
    pending++;
    touch();
    const done = () => { pending--; touch(); };
    this.addEventListener("loadend", done, { once: true });
    return open.apply(this, args);
  };
  window.matchMedia = window.matchMedia || (() => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }));
  for (const name of ["IntersectionObserver", "ResizeObserver"]) {
    window[name] = window[name] || class { observe() {} unobserve() {} disconnect() {} };
  }
  window.scrollTo = () => {};
  window.HTMLElement.prototype.scrollIntoView = () => {};
  window.HTMLMediaElement.prototype.play = () => Promise.resolve();
  window.HTMLMediaElement.prototype.pause = () => {};
  window.HTMLMediaElement.prototype.load = () => {};
  const timers = ["setTimeout", "setInterval"];
  for (const name of timers) {
    const original = window[name].bind(window);
    window[name] = (fn, ms, ...rest) => original((...a) => { touch(); return typeof fn === "function" ? fn(...a) : undefined; }, ms, ...rest);
  }
}

async function main() {
  if (!/^https?:\/\//i.test(url || "")) throw new Error("only http and https pages can be rendered");
  const virtualConsole = new VirtualConsole();
  const dom = await JSDOM.fromURL(url, {
    runScripts: "dangerously",
    resources: new Loader({ userAgent: agent }),
    pretendToBeVisual: true,
    userAgent: agent,
    virtualConsole,
    beforeParse: prepare,
  });
  const started = Date.now();
  await new Promise((resolve) => {
    const tick = () => {
      const idle = pending === 0 && Date.now() - lastActivity >= quiet;
      if (idle || Date.now() - started >= limit) return resolve();
      setTimeout(tick, 150);
    };
    tick();
  });
  process.stdout.write("<!DOCTYPE html>\n" + dom.window.document.documentElement.outerHTML);
  dom.window.close();
}

main().then(() => process.exit(0), (e) => { process.stderr.write(String(e && e.message || e) + "\n"); process.exit(2); });
