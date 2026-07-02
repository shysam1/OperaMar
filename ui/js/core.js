/* Núcleo compartido — API, estado, eventos, utilidades (OperaMar) */
window.OperaMar = window.OperaMar || {};

(() => {
  const O = window.OperaMar;

  O.ICONS = {
    ventanas: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M8 4v4"/></svg>`,
  };

  O.WIZARDS = {
    ventanas: {
      titulo: "Análisis de ventanas operacionales",
      ayuda: "Estima operatividad y ventanas de trabajo marítimo desde oleaje y viento (ERA5 o archivo local). Direcciones de procedencia; hora local Chile.",
      pasos: [
        { id: "datos", titulo: "Datos", ayuda: "Descarga ERA5 (viento incluido) o carga un archivo .nc/.mat/.csv. Períodos largos pueden tardar horas; el caché permite reanudar." },
        { id: "revision", titulo: "Revisión", ayuda: "Chequeos físicos automáticos y variables presentes. Se requiere Hs como mínimo." },
        { id: "faenas", titulo: "Faenas", ayuda: "Elige una o más faenas del catálogo o define una personalizada. Los umbrales son referenciales y editables." },
        { id: "resultados", titulo: "Resultados", ayuda: "KPIs, heatmap de operatividad y figuras por faena. Si hay varias faenas, compara en la tabla." },
        { id: "exportar", titulo: "Exportar", ayuda: "Excel, CSV de la serie, informe .docx y carpeta de figuras PNG." },
      ],
    },
  };

  O.state = {
    vista: "inicio",
    wizard: null,
    step: 0,
    ctx: {},
    busy: false,
    log: "",
    analisisHecho: false,
    prefs: {},
  };

  O.main = () => document.getElementById("main");
  O.windowEl = () => document.getElementById("window");

  O.api = () => window.pywebview?.api;

  O.py = async (fn, ...args) => {
    const a = O.api();
    if (!a || typeof a[fn] !== "function") {
      console.warn("API no disponible:", fn);
      return null;
    }
    return await a[fn](...args);
  };

  const taskWaiters = {};
  const taskRenewals = {};

  window.dispatchPyEvent = function (payload) {
    const { event, data } = payload;
    if (event === "log") {
      O.appendLog(data.msg);
      if (data.msg && /Tramo \d+\/\d+/i.test(data.msg)) {
        O.setStatus(data.msg.trim(), "proc");
      }
      Object.values(taskRenewals).forEach((arm) => arm());
    }
    if (event === "progress") O.setProgress(data.i, data.n);
    if (event === "task_start") O.setBusy(true, true);
    if (event === "task_done") {
      O.setBusy(false);
      const w = taskWaiters[data.id];
      if (w) { w(data); delete taskWaiters[data.id]; delete taskRenewals[data.id]; }
    }
  };

  O.waitTask = (id, timeoutMs = 600000, opts = {}) => {
    const renewOnActivity = Boolean(opts.renewOnActivity);
    const msgTimeout = opts.timeoutMessage || "Tiempo de espera agotado.";
    return new Promise((resolve) => {
      let timer;
      const arm = () => {
        clearTimeout(timer);
        timer = setTimeout(() => {
          if (taskWaiters[id]) {
            delete taskWaiters[id];
            delete taskRenewals[id];
            O.setBusy(false);
            resolve({ ok: false, error: msgTimeout });
          }
        }, timeoutMs);
      };
      taskWaiters[id] = (data) => {
        clearTimeout(timer);
        delete taskRenewals[id];
        resolve(data);
      };
      if (renewOnActivity) taskRenewals[id] = arm;
      arm();
    });
  };

  O.diasEntre = (inicio, fin) => {
    const t0 = Date.parse(String(inicio).trim());
    const t1 = Date.parse(String(fin).trim());
    if (Number.isNaN(t0) || Number.isNaN(t1) || t1 < t0) return 1;
    return Math.max(1, Math.round((t1 - t0) / 86400000) + 1);
  };

  O.defaultEra5Fin = () => {
    const y = new Date().getFullYear() - 1;
    return `${y}-12-31`;
  };

  O.defaultEra5Inicio = () => "1985-01-01";

  setInterval(() => { O.py("poll_eventos").catch(() => {}); }, 150);

  O.setBusy = (on, indeterminate = false) => {
    O.state.busy = on;
    const bar = document.querySelector(".progress-wrap");
    const inner = document.querySelector(".progress-bar");
    if (!bar) return;
    bar.classList.toggle("visible", on);
    if (inner) {
      inner.classList.toggle("indeterminate", on && indeterminate);
      if (!on) inner.style.width = "0%";
    }
    document.querySelectorAll(".btn.primary").forEach((b) => { b.disabled = on; });
  };

  O.setProgress = (i, n) => {
    const bar = document.querySelector(".progress-wrap");
    const inner = document.querySelector(".progress-bar");
    if (!bar || !inner) return;
    bar.classList.add("visible");
    inner.classList.remove("indeterminate");
    inner.style.width = `${Math.round(((i + 1) / n) * 100)}%`;
  };

  O.setStatus = (text, kind = "listo") => {
    const el = document.querySelector(".status-bar");
    if (!el) return;
    el.textContent = text;
    el.className = "status-bar" + (kind === "proc" ? " processing" : kind === "err" ? " error" : "");
  };

  O.appendLog = (msg) => {
    O.state.log += msg + (msg.endsWith("\n") ? "" : "\n");
    const pre = document.querySelector(".log-pre");
    if (pre) {
      pre.textContent = O.state.log;
      pre.scrollTop = pre.scrollHeight;
    }
  };

  O.clearLog = () => {
    O.state.log = "";
    const pre = document.querySelector(".log-pre");
    if (pre) pre.textContent = "";
  };

  O.esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

  O.fmtNum = (v, dec = 1) => {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    return Number(v).toFixed(dec);
  };

  O.renderStepper = (pasos, step) => pasos.map((p, i) => {
    const cls = i < step ? "done" : i === step ? "active" : "";
    const line = i < pasos.length - 1
      ? `<div class="step-line ${i < step ? "done" : ""}"></div>` : "";
    const label = p.titulo.length > 10 ? p.titulo.slice(0, 9) + "…" : p.titulo;
    const num = i < step ? "✓" : i + 1;
    return `<div class="step-item ${cls}"><div class="step-node">
      <div class="step-circle">${num}</div>
      <div class="step-label">${O.esc(label)}</div>
    </div></div>${line}`;
  }).join("");

  O.showLog = () => document.getElementById("log-panel")?.classList.remove("hidden");

  O.showPreview = (containerId, imgData, ruta) => {
    const box = document.getElementById(containerId);
    if (!box) return;
    if (!imgData) { box.innerHTML = ""; box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    box.innerHTML = `
      <div class="preview-panel">
        <img src="${imgData}" alt="Vista previa" class="preview-img"/>
        <div class="preview-actions">
          <button type="button" class="btn secondary btn-sm" data-open="${O.esc(ruta)}">Abrir archivo</button>
          <button type="button" class="btn secondary btn-sm" data-folder="${O.esc(ruta)}">Abrir carpeta</button>
        </div>
      </div>`;
    box.querySelector("[data-open]")?.addEventListener("click", (ev) => {
      O.py("abrir_archivo", ev.target.dataset.open);
    });
    box.querySelector("[data-folder]")?.addEventListener("click", (ev) => {
      O.py("abrir_en_explorador", ev.target.dataset.folder);
    });
  };

  O.guardarPrefs = async () => {
    await O.py("guardar_preferencias", JSON.stringify(O.state.prefs));
  };

  O.cargarPrefs = async () => {
    const res = await O.py("obtener_preferencias");
    if (res?.prefs) O.state.prefs = res.prefs;
  };

  O.persistirSesion = () => {
    if (!O.state.wizard) return;
    O.py("guardar_sesion_wizard", O.state.wizard, O.state.step, JSON.stringify(O.state.ctx));
  };

  O.updateNav = () => {
    document.querySelectorAll(".nav-item").forEach((n) => {
      n.classList.toggle("active",
        (n.dataset.nav === "inicio" && (O.state.vista === "inicio" || O.state.vista === "wizard")) ||
        (n.dataset.nav === "credenciales" && O.state.vista === "credenciales") ||
        (n.dataset.nav === "cache" && O.state.vista === "cache") ||
        (n.dataset.nav === "acerca" && O.state.vista === "acerca"));
    });
  };

  O.askConfirm = (text) => new Promise((resolve) => {
    const dlg = document.getElementById("dlg-confirm");
    let no = false;
    document.getElementById("confirm-text").textContent = text;
    document.getElementById("confirm-no").onclick = () => {
      no = true;
      dlg.close();
      resolve(false);
    };
    dlg.onclose = () => { if (!no) resolve(true); };
    dlg.showModal();
  });

  O.renderWizardShell = () => {
    const w = O.WIZARDS[O.state.wizard];
    const paso = w.pasos[O.state.step];
    O.setStatus("Listo.");
    O.main().innerHTML = `
      <h2 class="hero-title" style="font-size:22px">${O.esc(w.titulo)}</h2>
      <p class="hint wizard-ayuda">${O.esc(paso.ayuda || w.ayuda || "")}</p>
      <div class="stepper">${O.renderStepper(w.pasos, O.state.step)}</div>
      <p class="hint">Paso ${O.state.step + 1} de ${w.pasos.length}: ${O.esc(paso.titulo)}</p>
      <div class="inline-error hidden" id="inline-error"></div>
      <div class="progress-wrap"><div class="progress-bar"></div></div>
      <div class="status-bar">Listo.</div>
      <div id="step-body"></div>
      <div id="preview-box" class="hidden"></div>
      <div class="log-panel hidden" id="log-panel"><pre class="log-pre"></pre></div>
      <div class="wizard-foot">
        <button type="button" class="btn secondary" id="wiz-home">← Inicio</button>
        <div class="wizard-foot-right">
          <button type="button" class="btn secondary" id="wiz-back" ${O.state.step === 0 ? "disabled" : ""}>Atrás</button>
          <button type="button" class="btn primary" id="wiz-next">${O.state.step === w.pasos.length - 1 ? "Finalizar" : "Siguiente →"}</button>
        </div>
      </div>`;
    document.getElementById("wiz-home").onclick = () => {
      O.py("limpiar_sesion_wizard");
      O.views.renderInicio();
    };
    document.getElementById("wiz-back").onclick = async () => {
      O.wizard.collectStep();
      O.state.step--;
      await O.renderWizard();
    };
    document.getElementById("wiz-next").onclick = () => O.wizard.next();
  };

  O.renderWizard = async () => {
    O.state.vista = "wizard";
    O.updateNav();
    O.renderWizardShell();
    const paso = O.WIZARDS[O.state.wizard].pasos[O.state.step];
    if (O.state.wizard === "ventanas") await O.wizardVentanas.renderStep(paso.id);
  };

  O.startWizard = (id, ctx = null, step = 0) => {
    O.state.wizard = id;
    O.state.step = step;
    O.state.ctx = ctx || {};
    O.state.log = "";
    O.state.analisisHecho = false;
    O.applyPrefsToWizard();
    O.renderWizard().catch(console.error);
  };

  O.applyPrefsToWizard = () => {
    const p = O.state.prefs;
    if (O.state.wizard === "ventanas" && O.state.step === 0) {
      O.state.ctx.era5 = O.state.ctx.era5 || {};
      if (p.era5_lat) O.state.ctx.era5.lat = p.era5_lat;
      if (p.era5_lon) O.state.ctx.era5.lon = p.era5_lon;
      if (p.era5_inicio) O.state.ctx.era5.inicio = p.era5_inicio;
      if (p.era5_fin) O.state.ctx.era5.fin = p.era5_fin;
      if (p.proyecto) O.state.ctx.proyecto = p.proyecto;
      if (p.autor) O.state.ctx.autor = p.autor;
    }
  };

  O.onResize = () => {
    O.windowEl()?.classList.toggle("narrow", window.innerWidth < 720);
  };
})();
