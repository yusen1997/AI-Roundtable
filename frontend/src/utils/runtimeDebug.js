function normalizeError(error, component = "", info = "") {
  const message = error?.message || String(error || "Unknown frontend error");
  return {
    message,
    stack: error?.stack || "",
    component,
    info,
    timestamp: new Date().toISOString(),
  };
}

function showRuntimeToast(error) {
  if (typeof document === "undefined") return;
  let toast = document.getElementById("frontend-runtime-error-toast");
  if (!toast) {
    toast = document.createElement("button");
    toast.id = "frontend-runtime-error-toast";
    toast.type = "button";
    toast.style.cssText = [
      "position:fixed",
      "right:16px",
      "bottom:16px",
      "z-index:10000",
      "max-width:min(460px,calc(100vw - 32px))",
      "padding:12px 14px",
      "border:1px solid #fca5a5",
      "border-radius:12px",
      "background:#991b1b",
      "color:#fff",
      "font:12px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace",
      "text-align:left",
      "box-shadow:0 18px 50px rgb(0 0 0 / 24%)",
      "cursor:pointer",
      "white-space:pre-wrap",
    ].join(";");
    toast.addEventListener("click", () => toast.remove());
    document.body.appendChild(toast);
  }
  toast.textContent = `Frontend error\n${error.message || "Unknown error"}\nClick to dismiss`;
}

export function saveFrontendError(error, component = "", info = "") {
  const normalized = normalizeError(error, component, info);
  window.__frontend_error = normalized;
  showRuntimeToast(normalized);
  window.dispatchEvent(new CustomEvent("frontend-error", { detail: normalized }));
  return normalized;
}

export function saveVueError(error, instance = null, info = "") {
  const component = instance?.type?.name
    || instance?.type?.__name
    || instance?.proxy?.$options?.name
    || "";
  const normalized = saveFrontendError(error, component, info);
  window.__vue_last_error = normalized;
  return normalized;
}
