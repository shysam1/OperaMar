/* Vistas: inicio, credenciales, caché, acerca (OperaMar) */
window.OperaMar = window.OperaMar || {};

(() => {
  const O = window.OperaMar;

  O.views = {
    async renderInicio() {
      O.state.vista = "inicio";
      O.state.wizard = null;
      O.updateNav();
      const cds = (await O.py("estado_cds_credenciales")) || {};
      const rec = (await O.py("listar_recientes"))?.items || [];
      const ses = (await O.py("cargar_sesion_wizard"))?.sesion;
      const cdsBadge = cds.configurado
        ? `<span class="chip ok">CDS: ${O.esc(cds.key_enmascarada || cds.uid || "OK")}</span>`
        : `<span class="chip warn">CDS: sin configurar</span>`;

      let recHtml = "";
      if (rec.length) {
        recHtml = `<section class="home-section"><h3 class="section-title">Recientes</h3><div class="recientes-grid">${
          rec.slice(0, 6).map((it) => `
            <article class="rec-item" data-ruta="${O.esc(it.ruta)}">
              ${it.thumb ? `<img src="${it.thumb}" alt="" class="rec-thumb"/>` : `<div class="rec-thumb placeholder">${O.esc(it.tipo?.slice(0, 4) || "?")}</div>`}
              <span class="rec-name">${O.esc(it.nombre)}</span>
            </article>`).join("")
        }</div></section>`;
      }

      let sesHtml = "";
      if (ses?.wizard) {
        sesHtml = `<div class="resume-banner">
          <span>Sesión en curso: ${O.esc(O.WIZARDS[ses.wizard]?.titulo || ses.wizard)} (paso ${(ses.step || 0) + 1})</span>
          <button type="button" class="btn secondary btn-sm" id="resume-wizard">Continuar</button>
          <button type="button" class="btn link btn-sm" id="discard-wizard">Descartar</button>
        </div>`;
      }

      const p = O.state.prefs;
      const repeatEra5 = p.era5_lat
        ? `<button type="button" class="btn secondary btn-sm" id="repeat-era5">Repetir último ERA5 (${O.esc(p.era5_lat)}, ${O.esc(p.era5_lon)})</button>`
        : "";

      const pasos = O.WIZARDS.ventanas.pasos.map((s) => s.titulo);
      const flujo = pasos
        .map((t) => `<span class="flow-chip">${O.esc(t)}</span>`)
        .join('<span aria-hidden="true">→</span>');

      O.main().innerHTML = `
        <h2 class="hero-title">OperaMar</h2>
        <p class="hero-sub">Estima operatividad y ventanas de trabajo marítimo desde oleaje y viento (ERA5 o archivo local). ${cdsBadge}</p>
        ${sesHtml}
        <div class="hero-actions">
          <button type="button" class="btn primary hero-cta" id="start-ventanas">Nuevo análisis →</button>
          ${repeatEra5}
        </div>
        <div class="features">
          <div class="feature">
            <div class="feature-icon">🌊</div>
            <h4>Clima real de 40+ años</h4>
            <p>Descarga ERA5 (oleaje + viento) en cualquier punto del mar, o carga tu propia serie (.nc, .mat, .csv).</p>
          </div>
          <div class="feature">
            <div class="feature-icon">⚓</div>
            <h4>Faenas con umbrales</h4>
            <p>Catálogo editable: dragado, buceo, izaje y más. Ventanas de trabajo válidas según la duración mínima de cada faena.</p>
          </div>
          <div class="feature">
            <div class="feature-icon">📄</div>
            <h4>Entregables listos</h4>
            <p>Heatmaps de operatividad mes×año, Excel con formato, CSV horario e informe Word con un clic.</p>
          </div>
        </div>
        <div class="flow-strip">${flujo}</div>
        ${recHtml}
        <footer class="footer">
          <span>OperaMar — creado por Javier Tarrazón</span>
        </footer>`;

      document.getElementById("start-ventanas")?.addEventListener("click", () => {
        O.startWizard("ventanas");
      });
      document.getElementById("resume-wizard")?.addEventListener("click", () => {
        O.startWizard(ses.wizard, ses.ctx || {}, ses.step || 0);
      });
      document.getElementById("discard-wizard")?.addEventListener("click", async () => {
        await O.py("limpiar_sesion_wizard");
        O.views.renderInicio();
      });
      document.getElementById("repeat-era5")?.addEventListener("click", () => {
        O.startWizard("ventanas", {
          modo: "era5",
          era5: {
            lat: p.era5_lat, lon: p.era5_lon,
            inicio: p.era5_inicio, fin: p.era5_fin,
          },
        });
      });
      O.main().querySelectorAll(".rec-item").forEach((el) => {
        el.onclick = () => O.py("abrir_archivo", el.dataset.ruta);
      });
    },

    async renderCredenciales() {
      O.state.vista = "credenciales";
      O.state.wizard = null;
      O.updateNav();
      const st = (await O.py("estado_cds_credenciales")) || { configurado: false };
      const badgeCls = st.configurado ? "ok" : "pending";
      const badgeTxt = st.configurado
        ? `Configurado (${O.esc(st.key_enmascarada || st.uid)})`
        : "Sin configurar";
      O.main().innerHTML = `
        <h2 class="hero-title" style="font-size:22px">Credenciales ERA5 (Copernicus CDS)</h2>
        <p class="hero-sub">Cada persona usa su propia cuenta gratis. La clave se guarda solo en este equipo.</p>
        <div class="form-card">
          <div class="cds-status ${badgeCls}" id="cds-status">${badgeTxt}</div>
          <p class="hint">Archivo: <code id="cds-ruta">${O.esc(st.ruta || "")}</code></p>
          <ol class="instr-list">
            <li>Crea una cuenta en <a href="#" id="cds-open-web">cds.climate.copernicus.eu</a>.</li>
            <li>Acepta los términos del dataset <em>ERA5 single levels</em>.</li>
            <li>Copia la API key (<code>UID:API-KEY</code>) y pégala abajo.</li>
          </ol>
          <label class="field">URL del API
            <input type="text" id="cds-url" value="${O.esc(st.url || "https://cds.climate.copernicus.eu/api")}"/>
          </label>
          <label class="field">Clave API
            <input type="password" id="cds-key" autocomplete="off"
              placeholder="${st.configurado ? "Vacío = conservar clave actual" : "UID:API-KEY"}"/>
          </label>
          <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px">
            <button type="button" class="btn primary" id="cds-guardar">Guardar</button>
            <button type="button" class="btn secondary" id="cds-probar">Probar conexión</button>
          </div>
          <p class="hint" id="cds-msg"></p>
        </div>`;
      document.getElementById("cds-open-web").onclick = (ev) => {
        ev.preventDefault();
        O.py("abrir_url_externa", "https://cds.climate.copernicus.eu");
      };
      const setCdsMsg = (text, kind = "") => {
        const el = document.getElementById("cds-msg");
        if (!el) return;
        el.textContent = text;
        el.className = "hint" + (kind ? ` ${kind}` : "");
      };
      document.getElementById("cds-guardar").onclick = async () => {
        const res = await O.py("guardar_cds_credenciales",
          document.getElementById("cds-url").value,
          document.getElementById("cds-key").value);
        if (res?.ok) {
          document.getElementById("cds-key").value = "";
          setCdsMsg(res.mensaje || "Guardado.", "ok");
        } else setCdsMsg(res?.error || "Error.", "err");
      };
      document.getElementById("cds-probar").onclick = async () => {
        setCdsMsg("Probando…");
        const res = await O.py("probar_cds_credenciales",
          document.getElementById("cds-url").value,
          document.getElementById("cds-key").value);
        setCdsMsg(res?.ok ? (res.mensaje || "OK") : (res?.error || "Error"), res?.ok ? "ok" : "err");
      };
    },

    async renderCache() {
      O.state.vista = "cache";
      O.state.wizard = null;
      O.updateNav();
      const items = (await O.py("listar_cache_era5"))?.items || [];
      const rows = items.length ? items.map((it) => `
        <tr>
          <td>${O.esc(it.nombre)}</td>
          <td>${it.tiene_serie ? "✓" : "—"}</td>
          <td>${it.mb} MB</td>
          <td><button type="button" class="btn link btn-sm" data-del="${O.esc(it.carpeta)}">Borrar</button></td>
        </tr>`).join("") : `<tr><td colspan="4">No hay descargas ERA5 guardadas.</td></tr>`;

      O.main().innerHTML = `
        <h2 class="hero-title" style="font-size:22px">Caché ERA5</h2>
        <p class="hero-sub">Descargas guardadas en salidas/. Borrar libera espacio; los tramos en chunks/ se eliminan con la carpeta.</p>
        <div class="form-card table-wrap">
          <table class="data-table">
            <thead><tr><th>Carpeta</th><th>Serie</th><th>Tamaño</th><th></th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>`;
      O.main().querySelectorAll("[data-del]").forEach((btn) => {
        btn.onclick = async () => {
          if (!await O.askConfirm("¿Borrar esta descarga ERA5?")) return;
          const res = await O.py("eliminar_cache_era5", btn.dataset.del);
          if (res?.ok) O.views.renderCache();
          else O.notify(res?.error || "No se pudo borrar.");
        };
      });
    },

    async renderAcerca() {
      O.state.vista = "acerca";
      O.state.wizard = null;
      O.updateNav();
      const info = (await O.py("info_aplicacion")) || {};
      O.main().innerHTML = `
        <h2 class="hero-title" style="font-size:22px">Acerca de OperaMar</h2>
        <div class="form-card about-box">
          <p><strong>OperaMar</strong> — ventanas operacionales marítimas</p>
          <p>Versión: ${O.esc(info.version || "—")}</p>
          <p>Python: ${O.esc(info.python || "—")}</p>
          <p>Salidas: <code>${O.esc(info.salidas || "")}</code></p>
          <p>Repositorio: <code>${O.esc(info.repo || "")}</code></p>
          <p class="hint">Documentación: README.md y HANDOFF.md en la carpeta del proyecto.</p>
          <button type="button" class="btn secondary" id="abrir-salidas">Abrir carpeta salidas</button>
        </div>`;
      document.getElementById("abrir-salidas").onclick = () => {
        if (info.salidas) O.py("abrir_en_explorador", info.salidas);
      };
    },
  };
})();
