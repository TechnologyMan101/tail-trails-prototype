(() => {
  const worker = document.currentScript.dataset.workerUrl;
  if (!window.isSecureContext || !('serviceWorker' in navigator)) return;
  navigator.serviceWorker.register(worker).catch(error => {
    console.warn('Tail Trails offline page could not be registered.', error);
  });
})();
