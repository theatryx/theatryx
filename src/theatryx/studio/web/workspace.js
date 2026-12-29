import { $ } from "./forms.js";

const defaults = { events: [232, 325, 37], compare: [210, 310, 49], map: [210, 290, 24] };
export function setupWorkspace(onView, api, notify) {
  const editor = $("editor"), layout = $("layout");
  let preferences = {}, writes = Promise.resolve(), edited = false;
  api("workspace").then(saved => {
    if (edited || !Object.hasOwn(defaults, saved.layout)) return;
    preferences = saved;
    layout.value = saved.layout;
    resize();
  }).catch(() => notify("Could not load workspace settings. Using default sizes."));
  function save() {
    edited = true;
    preferences.layout = layout.value;
    const snapshot = structuredClone(preferences);
    writes = writes.then(() => api("workspace", snapshot))
      .catch(() => notify("Could not save workspace settings."));
  }
  function size() {
    const mode = layout.value, dims = preferences[mode];
    return Array.isArray(dims) && dims.length === 3 && dims.every(Number.isFinite)
      ? dims.slice() : defaults[mode].slice();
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
      preferences[layout.value] = values;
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
  layout.onchange = () => { expand(false); resize(); save(); onView(layout.value); };
  $("reset-layout").onclick = () => {
    preferences = {};
    layout.value = "events";
    layout.onchange();
  };
  return () => expand(false);
}
