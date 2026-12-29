import { $ } from "./forms.js";

const defaults = { events: [282, 325, 37], compare: [262, 310, 49], map: [262, 290, 24] };
export function setupWorkspace(api, notify) {
  const editor = $("editor"), menu = $("view-options");
  const panels = ["explorer", "properties"];
  let preferences = {}, writes = Promise.resolve(), edited = false;
  api("workspace").then(saved => {
    if (edited) return;
    // Adopt the last preset's dimensions once, then store one shared arrangement.
    const mode = Object.hasOwn(defaults, saved.layout) ? saved.layout : "events";
    preferences = { events: saved[mode] || defaults[mode] };
    for (const key of panels) preferences[key] = saved[key] !== false;
    restorePanels();
  }).catch(() => notify("Could not load panel settings. Using default sizes."));

  function save() {
    edited = true;
    const snapshot = structuredClone({layout: "events", ...preferences});
    writes = writes.then(() => api("workspace", snapshot))
      .catch(() => notify("Could not save panel settings."));
  }
  function size() {
    return (preferences.events || defaults.events).slice();
  }
  function restorePanels() {
    for (const key of panels) {
      const visible = preferences[key] !== false;
      $("show-" + key).checked = visible;
      editor.classList.toggle("hide-" + key, !visible);
    }
    resize();
  }
  function positionMenu() {
    const rect = $("view-button").getBoundingClientRect();
    menu.style.top = Math.max(4, Math.min(innerHeight - menu.offsetHeight - 6, rect.bottom + 5)) + "px";
    menu.style.right = Math.max(6, Math.min(innerWidth - menu.offsetWidth - 6, innerWidth - rect.right)) + "px";
  }
  menu.ontoggle = positionMenu;
  window.addEventListener("resize", positionMenu);
  for (const key of panels) {
    $("show-" + key).onchange = event => {
      preferences[key] = event.target.checked;
      expand(false);
      restorePanels();
      save();
    };
  }
  const bars = ["left-split", "right-split", "bottom-split"].map($);
  function resize(values = size()) {
    const w = editor.clientWidth, h = editor.clientHeight;
    if (!w || !h) return;
    const limits = [[174, Math.max(174, w * .30)], [256, Math.max(256, w * .35)], [144, Math.max(144, h - 342)]];
    const names = ["--left", "--right", "--bottom"];
    bars.forEach((bar, i) => {
      const [min, max] = limits[i];
      const px = Math.round(Math.min(max, Math.max(min, i === 2 ? values[i] * h / 100 : values[i])));
      editor.style.setProperty(names[i], px + "px");
      bar.setAttribute("aria-valuenow", px);
      bar.setAttribute("aria-valuemin", min);
      bar.setAttribute("aria-valuemax", Math.round(max));
    });
  }
  new ResizeObserver(() => resize()).observe(editor);
  bars.forEach((bar, index) => {
    const vertical = index < 2;
    function adjust(delta) {
      const values = size();
      values[index] = (Number(bar.getAttribute("aria-valuenow")) + (index ? -delta : delta))
        * (vertical ? 1 : 100 / editor.clientHeight);
      resize(values);
      values[index] = Number(bar.getAttribute("aria-valuenow")) * (vertical ? 1 : 100 / editor.clientHeight);
      preferences.events = values;
    }
    bar.onkeydown = (e) => {
      const keys = vertical ? ["ArrowLeft", "ArrowRight"] : ["ArrowUp", "ArrowDown"];
      if (!keys.includes(e.key)) return;
      e.preventDefault();
      adjust(keys[0] === e.key ? -16 : 16);
      save();
    };
    bar.onpointerdown = (e) => {
      bar.setPointerCapture(e.pointerId);
      let last = vertical ? e.clientX : e.clientY;
      bar.onpointermove = (event) => {
        const next = vertical ? event.clientX : event.clientY;
        adjust(next - last);
        last = next;
      };
      bar.onlostpointercapture = () => { bar.onpointermove = null; save(); };
    };
  });
  function expand(full) {
    editor.classList.toggle("full", full);
    $("expand").textContent = full ? "Restore" : "Expand";
    $("expand").setAttribute("aria-pressed", full);
  }
  $("expand").onclick = () => expand(!editor.classList.contains("full"));
  $("reset-layout").onclick = () => {
    preferences = {};
    expand(false);
    restorePanels();
    save();
    menu.hidePopover();
    $("view-button").focus();
  };
  return () => expand(false);
}
