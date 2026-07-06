/* Wizard OperaMar — 5 pasos: datos, revisión, faenas, resultados, exportar */
window.OperaMar = window.OperaMar || {};

(() => {
  const O = window.OperaMar;

  function statusErrorEra5(mensaje) {
    if (/credencial|cdsapirc|CDS/i.test(mensaje || "")) {
      return "Error: Faltan credenciales ERA5";
    }
    const txt = (mensaje || "Error al descargar").trim();
    return txt.startsWith("Error:") ? txt : `Error: ${txt}`;
  }

  function collectEra5Fields() {
    O.state.ctx.modo = document.querySelector('input[name="modo"]:checked')?.value || "archivo";
    O.state.ctx.era5 = {
      lat: document.getElementById("era5-lat")?.value,
      lon: document.getElementById("era5-lon")?.value,
      inicio: document.getElementById("era5-ini")?.value,
      fin: document.getElementById("era5-fin")?.value,
    };
    O.state.prefs.era5_lat = O.state.ctx.era5.lat;
    O.state.prefs.era5_lon = O.state.ctx.era5.lon;
    O.state.prefs.era5_inicio = O.state.ctx.era5.inicio;
    O.state.prefs.era5_fin = O.state.ctx.era5.fin;
    O.guardarPrefs();
  }

  function renderSemafaro(res) {
    if (!res?.validacion) return "";
    const vars = (res.variables || []).join(", ") || "—";
    const valWarn = (res.validacion || []).filter((v) => v.estado === "warn").length;
    let html = `<div class="semaforo">
      <span class="chip ok">Variables: ${O.esc(vars)}</span>
      <span class="chip ok">${res.n_pasos || 0} pasos</span>`;
    if (valWarn) html += `<span class="chip warn">${valWarn} avisos validación</span>`;
    if (!res.ok) html += `<span class="chip err">${O.esc(res.motivo || "Revisión no superada")}</span>`;
    html += "</div>";
    html += '<ul class="semaforo-list">';
    for (const v of res.validacion || []) {
      html += `<li class="sem-${v.estado}"><strong>${O.esc(v.nombre)}</strong> — ${O.esc(v.detalle || (v.estado === "ok" ? "OK" : ""))}</li>`;
    }
    html += "</ul>";
    html += `<details class="reporte-detalle"><summary>Reporte completo</summary><pre class="log-pre">${O.esc(res.reporte || "")}</pre></details>`;
    return html;
  }

  async function runRevision() {
    const res = await O.py("revision_datos_ventanas", O.state.ctx.ruta_datos);
    O.state.ctx.revision = res;
    O.state.ctx.revision_ok = res?.ok;
    O.state.ctx.revision_motivo = res?.motivo || "";
  }

  function faenaFromEditor(prefix = "fe") {
    const tp = document.getElementById(`${prefix}-tp`)?.value;
    const viento = document.getElementById(`${prefix}-viento`)?.value;
    const sectores = document.getElementById(`${prefix}-sectores`)?.value?.trim();
    const f = {
      nombre: document.getElementById(`${prefix}-nombre`)?.value?.trim() || "Faena personalizada",
      hs_max: parseFloat(document.getElementById(`${prefix}-hs`)?.value),
      duracion_min_h: parseFloat(document.getElementById(`${prefix}-dur`)?.value),
      tp_max: tp ? parseFloat(tp) : null,
      viento_max: viento ? parseFloat(viento) : null,
      solo_diurno: document.getElementById(`${prefix}-diurno`)?.checked || false,
      sectores_dir_bloqueados: null,
      descripcion: document.getElementById(`${prefix}-desc`)?.value || "",
    };
    if (sectores) {
      f.sectores_dir_bloqueados = sectores.split(";").map((s) => {
        const p = s.split(",").map((x) => parseFloat(x.trim()));
        return [p[0], p[1]];
      });
    }
    return f;
  }

  function loadFaenaToEditor(f, prefix = "fe") {
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v ?? ""; };
    set(`${prefix}-nombre`, f.nombre);
    set(`${prefix}-hs`, f.hs_max);
    set(`${prefix}-dur`, f.duracion_min_h);
    set(`${prefix}-tp`, f.tp_max ?? "");
    set(`${prefix}-viento`, f.viento_max ?? "");
    set(`${prefix}-desc`, f.descripcion || "");
    const diu = document.getElementById(`${prefix}-diurno`);
    if (diu) diu.checked = !!f.solo_diurno;
    if (f.sectores_dir_bloqueados?.length) {
      set(`${prefix}-sectores`, f.sectores_dir_bloqueados.map((s) => `${s[0]},${s[1]}`).join("; "));
    } else set(`${prefix}-sectores`, "");
  }

  function collectFaenasSeleccionadas() {
    // Cada faena marcada usa su versión editada (override) si existe.
    const out = [];
    const catalogo = O.state.ctx.catalogo || [];
    const overrides = O.state.ctx.faenaOverrides || {};
    document.querySelectorAll("[data-faena-idx]:checked").forEach((el) => {
      const idx = parseInt(el.dataset.faenaIdx, 10);
      out.push({ ...(overrides[idx] || catalogo[idx]) });
    });
    if (document.getElementById("faena-custom-enable")?.checked) {
      out.push(faenaFromEditor("fc"));
    }
    return out;
  }

  function editorFaenaHtml(prefix, titulo) {
    return `
      ${titulo ? `<h4 class="section-title">${titulo}</h4>` : ""}
      <div class="field-row">
        <label class="field">Nombre<input id="${prefix}-nombre"/></label>
        <label class="field">Hs máx [m]<input type="number" step="0.1" id="${prefix}-hs"/></label>
      </div>
      <div class="field-row">
        <label class="field">Tp máx [s] (opcional)<input type="number" step="0.1" id="${prefix}-tp"/></label>
        <label class="field">Viento máx [m/s] (opcional)<input type="number" step="0.1" id="${prefix}-viento"/></label>
      </div>
      <div class="field-row">
        <label class="field">Duración mín. ventana [h]<input type="number" step="0.5" id="${prefix}-dur"/></label>
        <label class="field checkbox-field"><input type="checkbox" id="${prefix}-diurno"/> Solo horario diurno</label>
      </div>
      <label class="field">Sectores de oleaje bloqueados (opcional)
        <input id="${prefix}-sectores" placeholder="315,45 — desde°,hasta° procedencia; varios separados por ;"/>
      </label>
      <label class="field">Descripción<textarea id="${prefix}-desc" rows="2"></textarea></label>`;
  }

  function kpiCards(kpi) {
    if (!kpi) return "";
    return `<div class="kpi-grid">
      <div class="kpi-card"><span class="kpi-label">Operatividad bruta</span><span class="kpi-value">${O.fmtNum(kpi.operatividad_bruta_pct)}%</span></div>
      <div class="kpi-card"><span class="kpi-label">Operatividad útil</span><span class="kpi-value">${O.fmtNum(kpi.operatividad_util_pct)}%</span></div>
      <div class="kpi-card"><span class="kpi-label">Ventanas/año</span><span class="kpi-value">${O.fmtNum(kpi.ventanas_por_anio, 1)}</span></div>
      <div class="kpi-card"><span class="kpi-label">Espera mediana</span><span class="kpi-value">${O.fmtNum(kpi.espera_mediana_h, 0)} h</span></div>
    </div>`;
  }

  function tablaComparativa(resultados) {
    const nombres = Object.keys(resultados || {});
    if (nombres.length < 2) return "";
    const filas = nombres.map((n) => {
      const k = resultados[n].kpi || {};
      return `<tr>
        <td>${O.esc(n)}</td>
        <td>${O.fmtNum(k.operatividad_bruta_pct)}</td>
        <td>${O.fmtNum(k.operatividad_util_pct)}</td>
        <td>${O.fmtNum(k.ventanas_por_anio, 1)}</td>
        <td>${O.fmtNum(k.espera_mediana_h, 0)}</td>
      </tr>`;
    }).join("");
    return `<div class="form-card" style="margin-top:16px">
      <h4 class="section-title">Comparación entre faenas</h4>
      <table class="data-table">
        <thead><tr><th>Faena</th><th>Bruta [%]</th><th>Útil [%]</th><th>Ventanas/año</th><th>Espera med. [h]</th></tr></thead>
        <tbody>${filas}</tbody>
      </table>
    </div>`;
  }

  async function previewDesdeRuta(ruta) {
    if (!ruta) return null;
    const res = await O.py("preview_archivo", ruta);
    return res?.ok ? res.img : null;
  }

  function renderResultadosFaena(nombre, data) {
    const ind = data.individuales || {};
    const thumbs = Object.keys(ind).map((k) => `
      <figure class="fig-thumb">
        <img data-preview-ruta="${O.esc(ind[k])}" alt="${O.esc(k)}" class="preview-lazy"/>
        <figcaption>${O.esc(k)}</figcaption>
      </figure>`).join("");
    const mp = data.multipanel || "";
    return `
      ${kpiCards(data.kpi)}
      <div class="preview-panel" style="margin-top:12px">
        <h4 class="section-title">Tablero multipanel</h4>
        ${mp
          ? `<img data-preview-ruta="${O.esc(mp)}" alt="Tablero" class="preview-img preview-lazy"/>`
          : "<p class='hint'>Sin vista previa.</p>"}
      </div>
      <div class="fig-grid">${thumbs}</div>`;
  }

  async function cargarPreviewsResultados(panel, data) {
    if (!panel || !data) return;
    const imgs = panel.querySelectorAll("img[data-preview-ruta]");
    await Promise.all([...imgs].map(async (img) => {
      const ruta = img.dataset.previewRuta;
      if (!ruta) return;
      img.alt = img.alt || "Figura";
      const src = await previewDesdeRuta(ruta);
      if (src) img.src = src;
      else img.replaceWith(Object.assign(document.createElement("p"), {
        className: "hint", textContent: "No se pudo cargar la figura.",
      }));
    }));
  }

  O.wizardVentanas = {
    async renderStep(id) {
      const body = document.getElementById("step-body");
      if (!body) return;
      if (id === "datos") body.innerHTML = this.stepDatos();
      if (id === "revision") body.innerHTML = this.stepRevision();
      if (id === "faenas") body.innerHTML = await this.stepFaenas();
      if (id === "resultados") body.innerHTML = this.stepResultados();
      if (id === "exportar") body.innerHTML = this.stepExportar();
      this.bind(id);
      if (id === "resultados") {
        const panel = document.getElementById("resultados-panel");
        const res = O.state.ctx.analisis;
        const activa = res?.resultados?.[O.state.ctx.faenaActiva];
        await cargarPreviewsResultados(panel, activa);
      }
    },

    stepDatos() {
      const c = O.state.ctx;
      const e = c.era5 || {};
      const ini = e.inicio ?? O.state.prefs.era5_inicio ?? O.defaultEra5Inicio();
      const fin = e.fin ?? O.state.prefs.era5_fin ?? O.defaultEra5Fin();
      const dias = O.diasEntre(ini, fin);
      const advLarga = dias > 730
        ? `<p class="hint warn">Período de ${dias} días: la descarga puede tardar varias horas. El caché por tramos permite reanudar si se interrumpe.</p>`
        : "";
      return `<div class="form-card">
        <label class="radio"><input type="radio" name="modo" value="archivo" ${c.modo !== "era5" ? "checked" : ""}/> Cargar archivo local (.nc / .mat / .csv)</label>
        <div class="field-row" style="margin-left:20px;margin-bottom:12px">
          <input type="text" id="ruta-arch" readonly placeholder="Ningún archivo" value="${O.esc(c.ruta_datos || "")}" style="flex:1"/>
          <button type="button" class="btn secondary" id="pick-arch">Archivo…</button>
        </div>
        <label class="radio"><input type="radio" name="modo" value="era5" ${c.modo === "era5" ? "checked" : ""}/> Descargar de ERA5 (oleaje + viento 10 m)</label>
        <div id="era5-fields" class="${c.modo === "era5" ? "" : "hidden"}" style="margin-left:20px">
          <div class="field-row">
            <label class="field">Latitud<input id="era5-lat" placeholder="-36.97" value="${O.esc(e.lat ?? O.state.prefs.era5_lat ?? "-36.97")}"/></label>
            <label class="field">Longitud<input id="era5-lon" placeholder="-73.16" value="${O.esc(e.lon ?? O.state.prefs.era5_lon ?? "-73.16")}"/></label>
          </div>
          <div class="field-row">
            <label class="field">Inicio<input id="era5-ini" value="${O.esc(ini)}"/></label>
            <label class="field">Fin<input id="era5-fin" value="${O.esc(fin)}"/></label>
          </div>
          <p class="hint">Viento incluido siempre. Direcciones de procedencia (0=N, 90=E).</p>
          ${advLarga}
          <button type="button" class="btn primary" id="era5-dl" style="margin-top:10px">Descargar ERA5</button>
          <p class="hint ${c.era5_descargado ? "ok" : ""}" id="era5-hint">${c.era5_descargado ? "Serie descargada." : ""}</p>
        </div>
      </div>`;
    },

    stepRevision() {
      const r = O.state.ctx.revision;
      return `<div class="form-card">${r ? renderSemafaro(r) : "<p>Cargando…</p>"}</div>`;
    },

    async stepFaenas() {
      if (!O.state.ctx.catalogo) {
        const res = await O.py("listar_faenas");
        O.state.ctx.catalogo = res?.faenas || [];
      }
      const cat = O.state.ctx.catalogo;
      const overrides = O.state.ctx.faenaOverrides || {};
      const checks = cat.map((f, i) => {
        const fx = overrides[i] || f;
        const sel = (O.state.ctx.faenasPrevias || []).some((x) => x.nombre === fx.nombre);
        return `<label class="radio faena-check-label">
          <input type="checkbox" data-faena-idx="${i}" ${sel ? "checked" : ""}/>
          <span data-faena-name="${i}">${O.esc(fx.nombre)}</span>
          <span class="hint" data-faena-hint="${i}">Hs≤${fx.hs_max} m · ${fx.duracion_min_h} h mín.</span>
        </label>`;
      }).join("");
      const opciones = cat.map((f, i) =>
        `<option value="${i}">${O.esc((overrides[i] || f).nombre)}</option>`).join("");
      return `<div class="form-card">
        <p class="hint warn"><strong>Umbrales referenciales:</strong> dependen del equipo y del procedimiento del contratista. Ajústalos según tu proyecto.</p>
        <h4 class="section-title">Catálogo</h4>
        <p class="hint">Marca las faenas que quieres analizar.</p>
        <div class="faena-checklist">${checks}</div>
        <hr class="soft-divider"/>
        <div class="field-row" style="align-items:flex-end">
          <label class="field" style="max-width:340px">Editar faena
            <select id="fe-sel">${opciones}</select>
          </label>
        </div>
        <p class="hint">Los cambios se guardan solos y se aplican al análisis si la faena está marcada.</p>
        ${editorFaenaHtml("fe", "")}
        <hr class="soft-divider"/>
        <label class="radio"><input type="checkbox" id="faena-custom-enable"/> Agregar faena personalizada</label>
        <div id="custom-faena-fields" class="hidden">${editorFaenaHtml("fc", "Faena personalizada")}</div>
      </div>`;
    },

    stepResultados() {
      const res = O.state.ctx.analisis;
      if (!res?.resultados) {
        return `<div class="form-card"><p class="hint">Ejecuta el análisis desde el paso anterior.</p></div>`;
      }
      const nombres = Object.keys(res.resultados);
      O.state.ctx.faenaActiva = O.state.ctx.faenaActiva || nombres[0];
      const tabs = nombres.map((n) =>
        `<button type="button" class="tab-btn ${n === O.state.ctx.faenaActiva ? "active" : ""}" data-tab-faena="${O.esc(n)}">${O.esc(n)}</button>`
      ).join("");
      const activa = res.resultados[O.state.ctx.faenaActiva];
      return `<div class="form-card">
        <div class="tab-bar">${tabs}</div>
        <div id="resultados-panel">${renderResultadosFaena(O.state.ctx.faenaActiva, activa)}</div>
        ${tablaComparativa(res.resultados)}
      </div>`;
    },

    stepExportar() {
      const res = O.state.ctx.analisis;
      const nombres = res ? Object.keys(res.resultados) : [];
      const faena = O.state.ctx.faenaActiva || nombres[0] || "";
      const dest = res?.resultados?.[faena]?.destino || "";
      return `<div class="form-card">
        <p class="hint">Exporta resultados de la faena activa: <strong>${O.esc(faena)}</strong></p>
        <div class="field-row">
          <label class="field">Proyecto / cliente<input id="exp-proyecto" value="${O.esc(O.state.ctx.proyecto || "")}"/></label>
          <label class="field">Autor<input id="exp-autor" value="${O.esc(O.state.ctx.autor || "")}"/></label>
        </div>
        <div class="field-row" style="margin-top:12px;flex-wrap:wrap;gap:8px">
          <button type="button" class="btn primary" id="exp-excel">Excel (.xlsx)</button>
          <button type="button" class="btn primary" id="exp-csv">CSV de la serie</button>
          <button type="button" class="btn primary" id="exp-informe">Informe (.docx)</button>
          <button type="button" class="btn secondary" id="exp-carpeta">Abrir carpeta de salidas</button>
        </div>
        <p class="hint" id="exp-msg"></p>
        ${dest ? `<p class="hint">Carpeta: <code>${O.esc(dest)}</code></p>` : ""}
      </div>`;
    },

    bind(id) {
      if (id === "datos") {
        document.querySelectorAll('input[name="modo"]').forEach((r) =>
          r.onchange = () => {
            document.getElementById("era5-fields").classList.toggle("hidden", r.value !== "era5" || !r.checked);
            if (r.checked) O.state.ctx.modo = r.value;
          });
        document.getElementById("pick-arch").onclick = async () => {
          const r = await O.py("elegir_archivo", "oleaje");
          if (r) {
            document.getElementById("ruta-arch").value = r;
            O.state.ctx.ruta_datos = r;
            O.state.ctx.era5_descargado = false;
            O.state.analisisHecho = false;
          }
        };
        for (const fid of ["era5-lat", "era5-lon", "era5-ini", "era5-fin"]) {
          document.getElementById(fid)?.addEventListener("input", () => {
            O.state.ctx.era5_descargado = false;
            O.state.analisisHecho = false;
          });
        }
        document.getElementById("era5-dl").onclick = async () => {
          collectEra5Fields();
          const e = O.state.ctx.era5;
          O.showLog();
          T_setStatus("Descargando ERA5…", "proc");
          O.state.ctx.era5_descargado = false;
          const start = await O.py("descargar_era5", e.lat, e.lon, e.inicio, e.fin, true, false);
          if (!start?.ok) { O.setStatus(statusErrorEra5(start?.error), "err"); return; }
          const dias = O.diasEntre(e.inicio, e.fin);
          const idleMs = Math.min(3600000, Math.max(1800000, dias * 90000));
          const done = await O.waitTask("era5", idleMs, {
            renewOnActivity: true,
            timeoutMessage: "Tiempo de espera agotado en la interfaz. Si el log sigue avanzando, la descarga continúa; pulsa Descargar otra vez para reanudar.",
          });
          if (done.ok) {
            O.state.ctx.ruta_datos = done.result.ruta;
            O.state.ctx.era5_descargado = true;
            O.state.ctx.era5_clave = `${e.lat}|${e.lon}|${e.inicio}|${e.fin}`;
            O.appendLog(done.result.log || "");
            const hint = document.getElementById("era5-hint");
            if (hint) {
              hint.textContent = "Descarga lista: " + done.result.ruta;
              hint.classList.add("ok");
            }
            O.setStatus("Listo.");
          } else {
            O.appendLog(done.error);
            O.setStatus(statusErrorEra5(done.error), "err");
          }
        };
      }

      if (id === "faenas") {
        // Cualquier cambio en faenas invalida el análisis anterior (si no,
        // "Siguiente" mostraría resultados obsoletos de la config previa).
        const invalidarAnalisis = () => { O.state.analisisHecho = false; };

        document.getElementById("faena-custom-enable")?.addEventListener("change", (ev) => {
          document.getElementById("custom-faena-fields").classList.toggle("hidden", !ev.target.checked);
          invalidarAnalisis();
        });
        document.querySelectorAll("[data-faena-idx]").forEach((cb) => {
          cb.addEventListener("change", invalidarAnalisis);
        });
        for (const fid of ["fc-nombre", "fc-hs", "fc-tp", "fc-viento",
                           "fc-dur", "fc-diurno", "fc-sectores", "fc-desc"]) {
          const el = document.getElementById(fid);
          el?.addEventListener("input", invalidarAnalisis);
          el?.addEventListener("change", invalidarAnalisis);
        }

        // Edición por dropdown: cada faena guarda su versión editada (override).
        O.state.ctx.faenaOverrides = O.state.ctx.faenaOverrides || {};
        const overrides = O.state.ctx.faenaOverrides;
        const sel = document.getElementById("fe-sel");

        const cargarEditor = (idx) => {
          O.state.ctx.faenaEditIdx = idx;
          loadFaenaToEditor(overrides[idx] || O.state.ctx.catalogo[idx], "fe");
        };
        const guardarEditor = () => {
          const idx = O.state.ctx.faenaEditIdx ?? 0;
          const f = faenaFromEditor("fe");
          overrides[idx] = f;
          invalidarAnalisis();
          const hint = document.querySelector(`[data-faena-hint="${idx}"]`);
          if (hint) hint.textContent = `Hs≤${f.hs_max} m · ${f.duracion_min_h} h mín.`;
          const nombre = document.querySelector(`[data-faena-name="${idx}"]`);
          if (nombre) nombre.textContent = f.nombre;
          const opt = sel?.options?.[idx];
          if (opt) opt.textContent = f.nombre;
        };

        if (sel && O.state.ctx.catalogo?.length) {
          const idxInicial = O.state.ctx.faenaEditIdx ?? 0;
          sel.value = String(idxInicial);
          cargarEditor(idxInicial);
          sel.onchange = () => cargarEditor(parseInt(sel.value, 10));
        }
        for (const fid of ["fe-nombre", "fe-hs", "fe-tp", "fe-viento",
                           "fe-dur", "fe-diurno", "fe-sectores", "fe-desc"]) {
          const el = document.getElementById(fid);
          el?.addEventListener("input", guardarEditor);
          el?.addEventListener("change", guardarEditor);
        }
      }

      if (id === "resultados") {
        document.querySelectorAll("[data-tab-faena]").forEach((btn) => {
          btn.onclick = async () => {
            O.state.ctx.faenaActiva = btn.dataset.tabFaena;
            const res = O.state.ctx.analisis.resultados[btn.dataset.tabFaena];
            document.querySelectorAll("[data-tab-faena]").forEach((b) =>
              b.classList.toggle("active", b === btn));
            const panel = document.getElementById("resultados-panel");
            panel.innerHTML = renderResultadosFaena(btn.dataset.tabFaena, res);
            await cargarPreviewsResultados(panel, res);
          };
        });
      }

      if (id === "exportar") {
        const faenaData = () => {
          const nombre = O.state.ctx.faenaActiva;
          return O.state.ctx.analisis?.resultados?.[nombre]?.faena;
        };
        const setMsg = (t, ok) => {
          const el = document.getElementById("exp-msg");
          if (el) { el.textContent = t; el.className = "hint" + (ok ? " ok" : " err"); }
        };
        document.getElementById("exp-proyecto")?.addEventListener("input", (ev) => {
          O.state.ctx.proyecto = ev.target.value;
          O.state.prefs.proyecto = ev.target.value;
          O.guardarPrefs();
        });
        document.getElementById("exp-autor")?.addEventListener("input", (ev) => {
          O.state.ctx.autor = ev.target.value;
          O.state.prefs.autor = ev.target.value;
          O.guardarPrefs();
        });
        document.getElementById("exp-excel").onclick = async () => {
          const f = faenaData();
          if (!f) return;
          O.setStatus("Generando Excel…", "proc");
          const res = await O.py("exportar_excel_ventanas", O.state.ctx.ruta_datos, JSON.stringify(f));
          if (res?.ok) {
            setMsg("Excel guardado: " + res.ruta, true);
            O.setStatus("Listo.");
            O.py("abrir_archivo", res.ruta);
          } else {
            setMsg(res?.error || "Error", false);
            O.setStatus("Error.", "err");
          }
        };
        document.getElementById("exp-csv").onclick = async () => {
          const f = faenaData();
          if (!f) return;
          O.setStatus("Generando CSV…", "proc");
          const res = await O.py("exportar_csv_serie", O.state.ctx.ruta_datos, JSON.stringify(f));
          if (res?.ok) {
            setMsg("CSV guardado: " + res.ruta, true);
            O.setStatus("Listo.");
            O.py("abrir_archivo", res.ruta);
          } else {
            setMsg(res?.error || "Error", false);
            O.setStatus("Error.", "err");
          }
        };
        document.getElementById("exp-informe").onclick = async () => {
          const f = faenaData();
          if (!f) return;
          const proyecto = document.getElementById("exp-proyecto")?.value || "";
          const autor = document.getElementById("exp-autor")?.value || "";
          O.setStatus("Generando informe…", "proc");
          const res = await O.py("exportar_informe", O.state.ctx.ruta_datos,
            JSON.stringify(f), proyecto, autor);
          if (res?.ok) {
            setMsg("Informe guardado: " + res.ruta, true);
            O.setStatus("Listo.");
            O.py("abrir_archivo", res.ruta);
          } else {
            setMsg(res?.error || "Error", false);
            O.setStatus("Error.", "err");
          }
        };
        document.getElementById("exp-carpeta").onclick = () => {
          const dest = O.state.ctx.analisis?.resultados?.[O.state.ctx.faenaActiva]?.destino;
          if (dest) O.py("abrir_en_explorador", dest);
        };
      }
    },

    collectStep() {
      if (O.state.step === 0 && O.state.ctx.modo === "era5") collectEra5Fields();
      if (O.state.step === 2) {
        O.state.ctx.faenasPrevias = collectFaenasSeleccionadas();
      }
      if (O.state.step === 4) {
        O.state.ctx.proyecto = document.getElementById("exp-proyecto")?.value || "";
        O.state.ctx.autor = document.getElementById("exp-autor")?.value || "";
      }
    },

    async validate() {
      O.clearFieldErrors();
      if (O.state.step === 0) {
        const modo = document.querySelector('input[name="modo"]:checked')?.value || O.state.ctx.modo || "archivo";
        O.state.ctx.modo = modo;
        if (modo === "archivo") {
          const r = document.getElementById("ruta-arch")?.value || O.state.ctx.ruta_datos;
          if (!r) { O.notify("Selecciona un archivo."); return false; }
          if (!(await O.py("ruta_existe", r))) { O.notify("El archivo no existe en disco."); return false; }
          O.state.ctx.ruta_datos = r;
        } else {
          if (!O.state.ctx.era5_descargado) { O.notify("Descarga la serie ERA5 primero."); return false; }
          collectEra5Fields();
          const e = O.state.ctx.era5 || {};
          const clave = `${e.lat}|${e.lon}|${e.inicio}|${e.fin}`;
          if (O.state.ctx.era5_clave && O.state.ctx.era5_clave !== clave) {
            O.notify("Cambiaste coordenadas o fechas; vuelve a descargar ERA5.");
            return false;
          }
        }
        return true;
      }
      if (O.state.step === 1) {
        if (!O.state.ctx.revision_ok) {
          O.notify(O.state.ctx.revision_motivo || "La revisión no superó los requisitos mínimos.");
          return false;
        }
        return true;
      }
      if (O.state.step === 2) {
        const faenas = collectFaenasSeleccionadas();
        if (!faenas.length) { O.notify("Selecciona al menos una faena."); return false; }
        for (const f of faenas) {
          if (!f.nombre || !f.hs_max || !f.duracion_min_h) {
            O.notify("Revisa nombre, Hs máx y duración mínima de cada faena.");
            return false;
          }
        }
        O.state.ctx.faenas = faenas;
        return true;
      }
      if (O.state.step === 3) {
        if (!O.state.analisisHecho) { O.notify("Espera a que termine el análisis."); return false; }
        return true;
      }
      return true;
    },

    async onNext() {
      if (O.state.step === 0) await runRevision();
      if (O.state.step === 2 && !O.state.analisisHecho) {
        O.showLog();
        O.setStatus("Analizando faenas…", "proc");
        const start = await O.py("analizar_faenas",
          O.state.ctx.ruta_datos, JSON.stringify(O.state.ctx.faenas));
        if (!start?.ok) {
          O.setStatus(start?.error || "Error", "err");
          throw new Error(start?.error || "No se pudo iniciar el análisis");
        }
        const done = await O.waitTask("analizar_faenas", 900000, { renewOnActivity: true });
        if (!done.ok) {
          O.setStatus(done.error || "Error", "err");
          throw new Error(done.error || "Análisis falló");
        }
        O.state.ctx.analisis = done.result;
        O.state.analisisHecho = true;
        const nombres = Object.keys(done.result.resultados || {});
        O.state.ctx.faenaActiva = nombres[0];
        O.setStatus("Listo.");
      }
    },
  };

  function T_setStatus(text, kind) {
    O.setStatus(text, kind);
  }

  O.wizard = {
    collectStep() {
      if (O.state.wizard === "ventanas") O.wizardVentanas.collectStep();
    },
    async validate() {
      if (O.state.wizard === "ventanas") return O.wizardVentanas.validate();
      return true;
    },
    async onNext() {
      if (O.state.wizard === "ventanas") await O.wizardVentanas.onNext();
    },
    async next() {
      const ok = await this.validate();
      if (!ok) return;
      this.collectStep();
      try {
        await this.onNext();
      } catch (e) {
        O.notify(e.message || "Error en el paso.");
        return;
      }
      const w = O.WIZARDS[O.state.wizard];
      if (O.state.step >= w.pasos.length - 1) {
        O.py("limpiar_sesion_wizard");
        O.views.renderInicio();
        return;
      }
      O.state.step++;
      O.persistirSesion();
      await O.renderWizard();
    },
  };
})();
