/* Bootstrap — navegación, atajos, arranque */
window.addEventListener("pywebviewready", () => {
  OperaMar.cargarPrefs().then(() => OperaMar.views.renderInicio());
});

document.addEventListener("DOMContentLoaded", () => {
  if (window.pywebview?.api) {
    OperaMar.cargarPrefs().then(() => OperaMar.views.renderInicio());
  }
});

document.querySelectorAll(".nav-item").forEach((n) => {
  n.onclick = () => {
    if (n.dataset.nav === "inicio") OperaMar.views.renderInicio();
    if (n.dataset.nav === "credenciales") OperaMar.views.renderCredenciales();
    if (n.dataset.nav === "cache") OperaMar.views.renderCache();
    if (n.dataset.nav === "acerca") OperaMar.views.renderAcerca();
  };
});

window.addEventListener("resize", () => OperaMar.onResize());
OperaMar.onResize();

document.addEventListener("keydown", (ev) => {
  if (ev.target.matches("input, textarea, select")) return;
  const O = OperaMar;
  if (ev.key === "Enter" && O.state.vista === "wizard" && !O.state.busy) {
    ev.preventDefault();
    O.wizard.next();
  }
  if (ev.key === "Escape" && O.state.vista === "wizard" && O.state.step > 0) {
    ev.preventDefault();
    O.wizard.collectStep();
    O.state.step--;
    O.renderWizard().catch(console.error);
  }
  if (ev.ctrlKey && ev.key.toLowerCase() === "l") {
    ev.preventDefault();
    O.clearLog();
  }
});
