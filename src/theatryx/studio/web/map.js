// Keep the editor and study views independent. Only the Cesium script is shared.
let loading;
export function createMap(el) {
const canvas = el("map2"),
  ctx = canvas.getContext("2d");
const earth = document.createElement("canvas");
earth.width = 1024;
earth.height = 512;
const surface = earth.getContext("2d");
let scenario,
  paths = {},
  selected,
  target,
  phase = 0,
  mode = "2d",
  viewer,
  onPick,
  placement;
let zoom = 1,
  cx = 0.5,
  cy = 0.5,
  drag,
  markers = [],
  generation = 0;
const rad = Math.PI / 180;
const plus = (a, b) => a.map((n, i) => n + b[i]);
const times = (a, k) => a.map((n) => n * k);
const unit = (a) => times(a, 1 / Math.hypot(...a));
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const mix = (a, b, t) => a.map((n, i) => n + (b[i] - n) * t);
const dot = (a, b) => a.reduce((s, n, i) => s + n * b[i], 0);
let footKey = "",
  footLines = [],
  footPending = false,
  footRequest;
function outline(view) {
  const key = JSON.stringify(view);
  if (key !== footKey && !footPending) {
    footPending = true;
    footRequest("footprint", { view })
      .then((r) => {
        footLines = r.segments.map((points) => ({ points, color: "#6ff4e7" }));
      })
      .catch((e) => {
        footLines = [];
        el("map-status").textContent = e.message;
      })
      .finally(() => {
        footKey = key;
        footPending = false;
        draw();
      });
  }
  return key === footKey ? footLines : [];
}

// Keep playback usable if a local imagery request drops during startup.
const missingTiles = new Set();
const retryTiles = el("retry-tiles");
let loadedTiles = 0;
function loadTile(x, y, attempt = 0) {
  const img = new Image();
  img.onload = () => {
    surface.drawImage(img, x * 256, (1 - y) * 256, 256, 256);
    canvas.dataset.tiles = String(++loadedTiles);
    draw();
  };
  img.onerror = () => {
    if (attempt < 2) {
      setTimeout(() => loadTile(x, y, attempt + 1), 250 * (attempt + 1));
      return;
    }
    missingTiles.add([x, y]);
    retryTiles.hidden = false;
  };
  img.src = "/cesium/Assets/Textures/NaturalEarthII/1/" + x + "/" + y + ".jpg";
}
retryTiles.onclick = () => {
  retryTiles.hidden = true;
  for (const [x, y] of missingTiles) loadTile(x, y);
  missingTiles.clear();
};
for (let x = 0; x < 4; x++)
  for (let y = 0; y < 2; y++) loadTile(x, y);

function lonlat([x, y, z]) {
  const r = Math.hypot(x, y);
  let lat = Math.atan2(z, r);
  for (let i = 0; i < 4; i++) {
    const s = Math.sin(lat),
      n = 6378137 / Math.sqrt(1 - 0.0066943799901413165 * s * s);
    lat = Math.atan2(z + 0.0066943799901413165 * n * s, r);
  }
  return [Math.atan2(y, x) / rad, lat / rad];
}
function siteFrame(site) {
  const p = site.location,
    lat = p.latitude_deg * rad,
    lon = p.longitude_deg * rad;
  const up = [
    Math.cos(lat) * Math.cos(lon),
    Math.cos(lat) * Math.sin(lon),
    Math.sin(lat),
  ];
  const east = [-Math.sin(lon), Math.cos(lon), 0],
    n = 6378137 / Math.sqrt(1 - 0.0066943799901413165 * up[2] ** 2);
  const pos = times(up, n + p.ellipsoid_height_m);
  pos[2] -= n * 0.0066943799901413165 * up[2];
  return { pos, up, first: cross(up, east), second: east };
}
function interpolate(rows,key,wrap=false) {
  const start=Date.parse(scenario.interval.start);
  const now=start+phase*(Date.parse(scenario.interval.end)-start);
  const i=rows.findIndex(r=>Date.parse(r.time)>=now);
  if(i<=0)return (i===0?rows[0]:rows.at(-1))[key];
  const a=rows[i-1],b=rows[i],delta=b[key]-a[key];
  return a[key]+(wrap?delta-360*Math.round(delta/360):delta)*(now-Date.parse(a.time))/(Date.parse(b.time)-Date.parse(a.time));
}
function frame(id){
  const profile=scenario.engineering?.platforms?.[id],r=profile?.route;
  const p=r?.length ? siteFrame({location:{latitude_deg:interpolate(r,"latitude_deg"),longitude_deg:interpolate(r,"longitude_deg",true),ellipsoid_height_m:interpolate(r,"height_m")}}):baseFrame(id);
  if(p&&profile?.attitude?.length){
    for(const [a,b,k] of [["first","second","yaw_deg"],["up","first","pitch_deg"],["up","second","roll_deg"]]){
      const t=interpolate(profile.attitude,k,true)*rad;
      [p[a],p[b]]=[plus(times(p[a],Math.cos(t)),times(p[b],Math.sin(t))),plus(times(p[b],Math.cos(t)),times(p[a],-Math.sin(t)))];
    }
  }
  return p;
}
function baseFrame(id) {
  if (scenario.facilities[id]) return siteFrame(scenario.facilities[id]);
  const p = paths[id];
  if (!p) return null;
  const f = phase * (p.positions.length - 1),
    i = Math.min(Math.floor(f), p.positions.length - 2),
    t = f - i;
  const interp = (a) => mix(a[i], a[i + 1], t),
    pos = interp(p.positions);
  return {
    pos,
    up: times(unit(pos), -1),
    first: unit(interp(p.along_track)),
    second: unit(interp(p.orbit_normal)),
  };
}
function geometry() {
  const objects = [],
    lines = [];
  for (const [id, item] of Object.entries({
    ...scenario.facilities,
    ...scenario.satellites,
  })) {
    const f = frame(id);
    if (!f) continue;
    objects.push({
      id,
      name: item.name,
      pos: f.pos,
      space: !!scenario.satellites[id],
    });
    const mobile=scenario.engineering?.platforms?.[id];
    for(const [key,poly] of Object.entries(mobile?.region||{})){
      if(poly.length>2)lines.push({points:[...poly,poly[0]].map(([latitude_deg,longitude_deg])=>
        siteFrame({location:{latitude_deg,longitude_deg,ellipsoid_height_m:0}}).pos),
        color:key==="exclusion"?"#ef796b":key==="allowed"?"#ace49a":"#f6c757",track:true});
    }
    const route=mobile?.route;
    if(route?.length&&!paths[id])lines.push({points:route.map(r=>siteFrame({location:{...r,ellipsoid_height_m:r.height_m}}).pos),color:"#69e0f7",track:true});
    if (paths[id])
      lines.push({
        points: paths[id].positions,
        color: "#a9e5ba",
        track: true,
      });
  }
  const sensor = scenario.sensors[selected];
  if (sensor) {
    const f = frame(sensor.platform),
      mount = structuredClone(sensor.mount);
    const opt=scenario.engineering?.sensors?.[selected]?.optics;
    if(opt){const angle=n=>Math.atan(n*opt.pixel_um/2000/opt.focal_mm)/rad;mount.half_angle_deg=angle(opt.width_px);mount.rectangle={vertical_half_angle_deg:angle(opt.height_px),roll_deg:mount.rectangle?.roll_deg||0};}
    if (f) {
      const tilt = mount.tilt_deg * rad,
        b = mount.bearing_deg * rad;
      let axis = plus(
        times(f.up, Math.cos(tilt)),
        times(
          plus(times(f.first, Math.cos(b)), times(f.second, Math.sin(b))),
          Math.sin(tilt),
        ),
      );
      const dest = target && frame(target);
      if (dest) {
        lines.push({ points: [f.pos, dest.pos], color: "#f4cc79" });
        if (mount.mode === "tracking") {
          const dir = unit(plus(dest.pos, times(f.pos, -1))),
            dot = Math.max(
              -1,
              Math.min(
                1,
                dir.reduce((v, n, i) => v + n * axis[i], 0),
              ),
            );
          const angle = Math.acos(dot),
            limit = mount.steering_limit_deg * rad;
          if (angle <= limit) axis = dir;
          else if (Math.sin(angle) > 1e-8)
            axis = plus(
              times(axis, Math.sin(angle - limit) / Math.sin(angle)),
              times(dir, Math.sin(limit) / Math.sin(angle)),
            );
        }
      }
      axis = unit(axis);
      let side = plus(
        times(f.first, -Math.sin(b)),
        times(f.second, Math.cos(b)),
      );
      side = plus(side, times(axis, -dot(side, axis)));
      if (Math.hypot(...side) < 1e-8)
        side = cross(axis, Math.abs(axis[2]) > 0.9 ? [1, 0, 0] : [0, 0, 1]);
      side = unit(side);
      let other = unit(cross(axis, side));
      const desired = plus(
        times(f.up, -Math.sin(tilt)),
        times(
          plus(times(f.first, Math.cos(b)), times(f.second, Math.sin(b))),
          Math.cos(tilt),
        ),
      );
      if (dot(other, desired) < 0) other = times(other, -1);
      const roll = (mount.rectangle?.roll_deg || 0) * rad;
      const horizontal = plus(
        times(side, Math.cos(roll)),
        times(other, Math.sin(roll)),
      );
      const vertical = plus(
        times(side, -Math.sin(roll)),
        times(other, Math.cos(roll)),
      );
      const ring = [],
        length = scenario.engineering?.platforms?.[sensor.platform]?.route?.length ? Math.min(50000,(scenario.engineering?.sensors?.[selected]?.max_range_km||5)*1000) : 550000,
        half = mount.half_angle_deg * rad;
      for (let j = 0; j <= 32; j++) {
        const a = (j * Math.PI) / 16,
          edge = mount.rectangle
            ? unit(
                plus(
                  axis,
                  plus(
                    times(
                      horizontal,
                      (Math.tan(half) * Math.cos(a)) /
                        Math.max(Math.abs(Math.cos(a)), Math.abs(Math.sin(a))),
                    ),
                    times(
                      vertical,
                      (Math.tan(mount.rectangle.vertical_half_angle_deg * rad) *
                        Math.sin(a)) /
                        Math.max(Math.abs(Math.cos(a)), Math.abs(Math.sin(a))),
                    ),
                  ),
                ),
              )
            : plus(
                times(axis, Math.cos(half)),
                times(
                  plus(times(side, Math.cos(a)), times(other, Math.sin(a))),
                  Math.sin(half),
                ),
              );
        const point = plus(f.pos, times(edge, length));
        ring.push(point);
        if (j % 8 === 0)
          lines.push({ points: [f.pos, point], color: "#ffd490" });
      }
      lines.push({ points: ring, color: "#ffd490" });
      if (scenario.satellites[sensor.platform])
        lines.push(
          ...outline({
            origin_m: f.pos,
            boresight: axis,
            horizontal,
            vertical,
            shape: mount.rectangle ? "rectangle" : "cone",
            horizontal_deg: mount.half_angle_deg,
            vertical_deg:
              mount.rectangle?.vertical_half_angle_deg || mount.half_angle_deg,
          }),
        );
    }
  }
  return { objects, lines };
}
function layout() {
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    scale = Math.min(w / 2, h) * zoom;
  return {
    w,
    h,
    mw: 2 * scale,
    mh: scale,
    x: w / 2 - cx * 2 * scale,
    y: h / 2 - cy * scale,
  };
}
function draw() {
  if (!scenario || !canvas.isConnected || el("editor").hidden) return;
  if (mode === "3d" && viewer) {
    draw3();
    return;
  }
  const d = layout();
  if (!d.w || !d.h) return;
  const dpi = window.devicePixelRatio || 1;
  if (
    canvas.width !== Math.round(d.w * dpi) ||
    canvas.height !== Math.round(d.h * dpi)
  ) {
    canvas.width = Math.round(d.w * dpi);
    canvas.height = Math.round(d.h * dpi);
  }
  ctx.setTransform(dpi, 0, 0, dpi, 0, 0);
  ctx.fillStyle = "#172f34";
  ctx.fillRect(0, 0, d.w, d.h);
  ctx.drawImage(earth, d.x, d.y, d.mw, d.mh);
  ctx.fillStyle = "rgba(15,49,48,.22)";
  ctx.fillRect(d.x, d.y, d.mw, d.mh);
  const xy = ([lon, lat]) => [
    d.x + ((lon + 180) / 360) * d.mw,
    d.y + ((90 - lat) / 180) * d.mh,
  ];
  ctx.strokeStyle = "rgba(230,247,240,.18)";
  ctx.lineWidth = 0.6;
  ctx.beginPath();
  for (let a = -180; a <= 180; a += 30) {
    let [x] = xy([a, 0]);
    ctx.moveTo(x, d.y);
    ctx.lineTo(x, d.y + d.mh);
  }
  for (let a = -60; a <= 60; a += 30) {
    let [, y] = xy([0, a]);
    ctx.moveTo(d.x, y);
    ctx.lineTo(d.x + d.mw, y);
  }
  ctx.stroke();
  const { objects, lines } = geometry();
  for (const line of lines) {
    ctx.beginPath();
    ctx.strokeStyle = line.color;
    ctx.lineWidth = line.track ? 1.6 : 1;
    let last;
    for (const p of line.points) {
      const [x, y] = xy(lonlat(p));
      if (last === undefined || Math.abs(x - last) > d.mw / 2) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      last = x;
    }
    ctx.stroke();
  }
  markers = [];
  const labels = [];
  const clusters=new Map();
  if(objects.length>80){
    for(const obj of objects){
      if([selected,target,scenario.sensors[selected]?.platform].includes(obj.id))continue;
      const [x,y]=xy(lonlat(obj.pos)),cell=Math.floor(x/20)+"/"+Math.floor(y/20);
      if(!clusters.has(cell))clusters.set(cell,[]);
      clusters.get(cell).push(obj);
    }
  }
  ctx.font = "600 12px Segoe UI, sans-serif";
  for (const obj of objects) {
    const [x, y] = xy(lonlat(obj.pos));
    markers.push({ id: obj.id, x, y });
    const cell=clusters.get(Math.floor(x/20)+"/"+Math.floor(y/20));
    if(cell?.length>1&&cell.includes(obj)){
      if(cell[0]===obj){
        ctx.fillStyle="#184d44";ctx.beginPath();ctx.arc(x,y,11,0,Math.PI*2);ctx.fill();
        ctx.fillStyle="#fff";ctx.fillText(String(cell.length),x-ctx.measureText(String(cell.length)).width/2,y+4);
      }
      continue;
    }
    ctx.fillStyle = obj.space ? "#d1f88e" : "#fff";
    ctx.strokeStyle = "#183531";
    ctx.lineWidth = 2;
    ctx.beginPath();
    if (obj.space) {
      ctx.moveTo(x, y - 6);
      ctx.lineTo(x + 6, y);
      ctx.lineTo(x, y + 6);
      ctx.lineTo(x - 6, y);
      ctx.closePath();
    } else ctx.arc(x, y, 5, 0, 2 * Math.PI);
    ctx.fill();
    ctx.stroke();
    if (
      obj.id === selected ||
      obj.id === target ||
      scenario.sensors[selected]?.platform === obj.id
    ) {
      ctx.beginPath();
      ctx.arc(x, y, 9, 0, 2 * Math.PI);
      ctx.strokeStyle = "#ffdb84";
      ctx.stroke();
    }
    ctx.lineWidth = 3;
    ctx.strokeStyle = "#15332f";
    const width = ctx.measureText(obj.name).width;
    const left = x + 10 + width > ctx.canvas.clientWidth ? x - width - 10 : x + 10;
    const row = [-5, 14, -23, 32].map((dy) => y + dy).find((bottom) =>
      bottom >= 12 && bottom <= ctx.canvas.clientHeight &&
      !labels.some((r) => Math.abs(r.bottom - bottom) < 16 &&
        r.left < left + width + 3 && r.right > left - 3));
    if (row === undefined) continue;
    labels.push({ left, right: left + width, bottom: row });
    ctx.strokeText(obj.name, left, row);
    ctx.fillStyle = "white";
    ctx.fillText(obj.name, left, row);
  }
}
const trackPositions = new WeakMap();
function draw3() {
  const C = window.Cesium,
    { objects, lines } = geometry(),
    ent = viewer.entities;
  ent.suspendEvents();
  try {
    const active = new Set();
    for (const obj of objects) {
      active.add(obj.id);
      const position = C.Cartesian3.fromArray(obj.pos);
      const existing = ent.getById(obj.id);
      if (existing) {
        existing.position.setValue(position);
        existing.label.text = obj.name;
        existing.point.color = C.Color.fromCssColorString(
          obj.space ? "#ceef95" : "#ffffff",
        );
        continue;
      }
      ent.add({
        id: obj.id,
        position,
        point: {
          pixelSize: 10,
          color: C.Color.fromCssColorString(obj.space ? "#ceef95" : "#ffffff"),
          outlineWidth: 2,
          outlineColor: C.Color.DARKSLATEGRAY,
        },
        label: {
          text: obj.name,
          font: "14px sans-serif",
          pixelOffset: new C.Cartesian2(12, -9),
          horizontalOrigin: C.HorizontalOrigin.LEFT,
          style: C.LabelStyle.FILL_AND_OUTLINE,
          outlineWidth: 3,
        },
      });
    }
    for (const [index, line] of lines.entries()) {
      const id = "line:" + index;
      active.add(id);
      let positions = line.track && trackPositions.get(line.points);
      if (!positions) {
        positions = line.points.map((p) => C.Cartesian3.fromArray(p));
        if (line.track) trackPositions.set(line.points, positions);
      }
      const existing = ent.getById(id);
      if (existing) {
        existing.polyline.positions.setValue(positions);
        existing.polyline.width = line.track ? 2 : 1.5;
        existing.polyline.material.color.setValue(
          C.Color.fromCssColorString(line.color),
        );
      } else
        ent.add({
          id,
          polyline: {
            positions,
            width: line.track ? 2 : 1.5,
            arcType: C.ArcType.NONE,
            material: C.Color.fromCssColorString(line.color),
          },
        });
    }
    for (const entity of [...ent.values])
      if (!active.has(entity.id)) ent.remove(entity);
  } finally {
    ent.resumeEvents();
  }
  viewer.scene.requestRender();
}
async function globe() {
  if (!loading)
    loading = new Promise((resolve, reject) => {
      window.CESIUM_BASE_URL = "/cesium/";
      const script = document.createElement("script");
      script.src = "/cesium/Cesium.js";
      script.onload = resolve;
      script.onerror = () =>
        reject(Error("Could not load the installed globe viewer"));
      document.head.append(script);
    });
  await loading;
  if (viewer) return;
  const C = window.Cesium;
  viewer = new C.Viewer(el("map3"), {
    baseLayer: false,
    baseLayerPicker: false,
    geocoder: false,
    timeline: false,
    animation: false,
    infoBox: false,
    selectionIndicator: false,
    homeButton: false,
    navigationHelpButton: false,
    sceneModePicker: false,
    fullscreenButton: false,
    requestRenderMode: true,
    skyBox: false,
    skyAtmosphere: false,
    shouldAnimate: false,
  });
  const provider = await C.TileMapServiceImageryProvider.fromUrl(
    "/cesium/Assets/Textures/NaturalEarthII/",
  );
  viewer.imageryLayers.addImageryProvider(provider);
  viewer.scene.globe.enableLighting = false;
  viewer.scene.postRender.addEventListener(() => {
    el("map3").setAttribute(
      "aria-busy",
      String(!viewer.scene.globe.tilesLoaded),
    );
  });
  viewer.screenSpaceEventHandler.setInputAction((e) => {
    const id = viewer.scene.pick(e.position)?.id?.id;
    if (id && (scenario.facilities[id] || scenario.satellites[id])) onPick(id);
  }, C.ScreenSpaceEventType.LEFT_CLICK);
  viewer.camera.setView({
    destination: C.Cartesian3.fromDegrees(-40, 20, 17000000),
  });
}
async function setMode(next) {
  const request = ++generation;
  if (next === "3d") {
    el("map-status").textContent = "Opening globe…";
    try {
      el("map3").hidden = false;
      await globe();
    } catch (e) {
      el("map-status").textContent =
        "3D requires WebGL 2. The 2D map is available.";
      next = "2d";
    }
  } else el("map-status").textContent = "";
  if (request !== generation) return;
  mode = next;
  el("map2").hidden = mode !== "2d";
  el("map3").hidden = mode !== "3d";
  el("view2").setAttribute("aria-pressed", String(mode === "2d"));
  el("view3").setAttribute("aria-pressed", String(mode === "3d"));
  if (mode === "3d") {
    el("map-status").textContent = "";
    viewer.resize();
  }
  draw();
}
function update(doc, data, id, fraction, observed) {
  scenario = doc;
  paths = Object.assign(Object.create(null), data);
  selected = id;
  phase = fraction;
  target = observed;
  draw();
}
function locate(id) {
  const p=frame(id);
  if (!p) return false;
  const [lon,lat]=lonlat(p.pos);
  if (mode==="3d" && viewer) {
    const C=window.Cesium;
    const point=C.Cartesian3.fromArray(p.pos);
    const height=C.Cartographic.fromCartesian(point).height;
    viewer.camera.setView({destination:C.Cartesian3.fromDegrees(lon,lat,Math.max(0,height)+2000000)});
  } else {
    cx=(lon+180)/360;
    cy=(90-lat)/180;
    zoom=Math.max(4,zoom);
  }
  draw();
  return true;
}
function initMap(pick, request) {
  onPick = pick;
  footRequest = request;
  new ResizeObserver(draw).observe(el("map-area"));
}
function placeFacility(callback) {
  setMode("2d");
  placement = callback;
  canvas.classList.add("placing");
  el("place").hidden = false;
  el("map-status").textContent = "Click the map to place the facility";
}
function cancelPlace() {
  placement = null;
  canvas.classList.remove("placing");
  el("place").hidden = true;
  el("map-status").textContent = "";
}
el("place").onclick = cancelPlace;
canvas.onpointerdown = (e) => {
  drag = { x: e.clientX, y: e.clientY, cx, cy };
  canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove = (e) => {
  if (!drag || placement) return;
  const d = layout();
  cx = Math.max(0, Math.min(1, drag.cx - (e.clientX - drag.x) / d.mw));
  cy = Math.max(0, Math.min(1, drag.cy - (e.clientY - drag.y) / d.mh));
  draw();
};
canvas.onpointerup = (e) => {
  if (!drag) return;
  const moved = Math.hypot(e.clientX - drag.x, e.clientY - drag.y);
  drag = null;
  if (moved > 5) return;
  const box = canvas.getBoundingClientRect(),
    x = e.clientX - box.left,
    y = e.clientY - box.top,
    d = layout();
  if (placement) {
    const lon = ((x - d.x) / d.mw) * 360 - 180,
      lat = 90 - ((y - d.y) / d.mh) * 180;
    if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return;
    const fn = placement;
    cancelPlace();
    fn(lat, lon);
  } else {
    const hit = markers.find((p) => Math.hypot(p.x - x, p.y - y) < 14);
    if (hit) onPick(hit.id);
  }
};
function magnify(amount) {
  if (mode === "3d") {
    const c = viewer.camera;
    c.zoomIn(c.positionCartographic.height * (amount > 1 ? 0.35 : -0.5));
    viewer.scene.requestRender();
  } else {
    zoom = Math.max(1, Math.min(16, zoom * amount));
    if (zoom === 1) {
      cx = cy = 0.5;
    }
    draw();
  }
}
el("zoom-in").onclick = () => magnify(1.5);
el("zoom-out").onclick = () => magnify(1 / 1.5);
el("fit").onclick = () => {
  if (mode === "3d") {
    viewer.camera.setView({
      destination: window.Cesium.Cartesian3.fromDegrees(-40, 20, 17000000),
    });
    viewer.scene.requestRender();
  } else {
    zoom = 1;
    cx = cy = 0.5;
    draw();
  }
};
el("view2").onclick = () => setMode("2d");
el("view3").onclick = () => setMode("3d");
return {setMode,update,locate,initMap,placeFacility,cancelPlace};
}

export const {setMode,update,locate,initMap,placeFacility,cancelPlace} =
  createMap(id=>document.getElementById(id));
