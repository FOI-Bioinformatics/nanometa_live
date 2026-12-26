// Camera layer for the video recordings: captions, title cards, a visible
// pointer, the "Simulated data" label and zoom.
//
// Everything is drawn in one element appended to <html>, beside <body>, so
// the application's own content is never edited. Zoom is a transform on
// <body>: framing, not a change to what the application shows.
(() => {
  if (window.__nmv) return;
  const LOGO = window.__nmv_logo || "";
  const css = `
    #nmv-root { position: fixed; inset: 0; z-index: 2147483647;
      pointer-events: none; font-family: Inter, "Segoe UI", system-ui, sans-serif; }
    #nmv-cover { position: absolute; inset: 0; background: #ffffff;
      display: flex; flex-direction: column; align-items: center;
      justify-content: center; text-align: center; opacity: 1;
      transition: opacity 500ms ease; }
    #nmv-cover img { height: 150px; margin-bottom: 56px; border-radius: 10px; }
    #nmv-cover h1 { font-size: 76px; font-weight: 650; color: #0f2b46;
      margin: 0 140px; line-height: 1.12; letter-spacing: -0.5px; }
    #nmv-cover p { font-size: 36px; color: #4a6076; margin: 34px 220px 0;
      line-height: 1.35; font-weight: 400; }
    #nmv-cover small { font-size: 27px; color: #1f6f8b; margin-top: 64px;
      font-weight: 500; letter-spacing: 0.2px; }
    #nmv-caption { position: absolute; left: 50%; bottom: 46px;
      transform: translateX(-50%); max-width: 1400px; padding: 20px 38px;
      background: rgba(13, 27, 42, 0.92); color: #fff; font-size: 35px;
      line-height: 1.32; font-weight: 500; border-radius: 14px;
      text-align: center; opacity: 0; transition: opacity 280ms ease;
      box-shadow: 0 10px 34px rgba(0, 0, 0, 0.30); }
    #nmv-label { position: absolute; left: 24px; bottom: 54px;
      padding: 7px 16px; background: #fff7e0; color: #7a4b00;
      border: 2px solid #e0a100; border-radius: 999px; font-size: 20px;
      font-weight: 600; opacity: 0; transition: opacity 280ms ease;
      box-shadow: 0 3px 10px rgba(0, 0, 0, 0.15); }
    #nmv-pointer { position: absolute; left: 0; top: 0; width: 34px;
      height: 34px; opacity: 0; transition: opacity 200ms ease;
      filter: drop-shadow(0 2px 3px rgba(0, 0, 0, 0.45)); }
    #nmv-ring { position: absolute; left: 0; top: 0; width: 22px; height: 22px;
      margin: -11px 0 0 -11px; border-radius: 50%;
      border: 4px solid rgba(13, 110, 253, 0.85); opacity: 0; }
    #nmv-ring.nmv-go { animation: nmv-ring 520ms ease-out; }
    @keyframes nmv-ring { from { opacity: 0.95; transform: scale(0.6); }
      to { opacity: 0; transform: scale(3.4); } }
  `;
  const root = document.createElement("div");
  root.id = "nmv-root";
  root.innerHTML = `<style>${css}</style>
    <div id="nmv-label">Simulated data</div>
    <div id="nmv-ring"></div>
    <svg id="nmv-pointer" viewBox="0 0 24 24"><path fill="#111" stroke="#fff"
      stroke-width="1.4" d="M4 2 L4 19 L8.6 14.9 L11.6 21.6 L14.4 20.4
      L11.5 13.8 L17.8 13.8 Z"/></svg>
    <div id="nmv-caption"></div>
    <div id="nmv-cover">${LOGO ? `<img src="${LOGO}">` : ""}<h1></h1><p></p><small></small></div>`;
  const attach = () => document.documentElement.appendChild(root);
  if (document.documentElement) attach();
  else document.addEventListener("readystatechange", attach, { once: true });

  const $ = (id) => root.querySelector(id);
  let scale = 1, tx = 0, ty = 0;

  const applyZoom = () => {
    const body = document.body;
    body.style.transformOrigin = "0 0";
    body.style.transition = "transform 750ms cubic-bezier(0.4, 0, 0.2, 1)";
    body.style.transform =
      scale === 1 && !tx && !ty ? "" : `translate(${tx}px, ${ty}px) scale(${scale})`;
  };

  window.__nmv = {
    card(title, subtitle, footer) {
      $("#nmv-cover h1").textContent = title || "";
      $("#nmv-cover p").textContent = subtitle || "";
      $("#nmv-cover small").textContent = footer || "";
      $("#nmv-cover").style.opacity = "1";
      $("#nmv-caption").style.opacity = "0";
      $("#nmv-pointer").style.opacity = "0";
    },
    reveal() { $("#nmv-cover").style.opacity = "0"; },
    caption(text) {
      const el = $("#nmv-caption");
      if (!text) { el.style.opacity = "0"; return; }
      if (el.style.opacity === "1" && el.textContent !== text) {
        el.style.opacity = "0";
        setTimeout(() => { el.textContent = text; el.style.opacity = "1"; }, 280);
      } else { el.textContent = text; el.style.opacity = "1"; }
    },
    label(on) { $("#nmv-label").style.opacity = on ? "1" : "0"; },
    // Frame an element: scale <body> so the element fills the height left
    // above the caption (at most `maxScale`, 1.8 by default). An element
    // too wide to fit at that scale keeps its left edge in view, since
    // that is where the text starts; a narrower one is centred. Nothing
    // beyond the page's own edges is ever shown.
    zoomTo(el, maxScale) {
      const r = el.getBoundingClientRect();
      const sx = window.scrollX, sy = window.scrollY;
      // Undo the current transform to get the element's own page box.
      const x = (r.left + sx - tx) / scale, y = (r.top + sy - ty) / scale;
      const w = r.width / scale, h = r.height / scale;
      const vw = window.innerWidth, vh = window.innerHeight;
      const s = Math.max(1, Math.min(maxScale || 1.8, ((vh - 190) * 0.9) / h));
      let nx = s * w > vw * 0.96 ? 30 + sx - s * x
                                 : vw / 2 + sx - s * (x + w / 2);
      let ny = (vh - 150) / 2 + sy - s * (y + h / 2);
      const docW = document.body.scrollWidth, docH = document.body.scrollHeight;
      nx = Math.min(sx, Math.max(vw + sx - s * docW, nx));
      ny = Math.min(sy, Math.max(vh + sy - s * docH, ny));
      scale = s; tx = nx; ty = ny;
      applyZoom();
    },
    zoomOff() { scale = 1; tx = 0; ty = 0; applyZoom(); },
  };

  document.addEventListener("mousemove", (e) => {
    const p = $("#nmv-pointer");
    p.style.opacity = "1";
    p.style.transform = `translate(${e.clientX - 5}px, ${e.clientY - 3}px)`;
    $("#nmv-ring").style.left = e.clientX + "px";
    $("#nmv-ring").style.top = e.clientY + "px";
  }, true);
  document.addEventListener("mousedown", () => {
    const ring = $("#nmv-ring");
    ring.classList.remove("nmv-go");
    void ring.offsetWidth;
    ring.classList.add("nmv-go");
  }, true);
})();
