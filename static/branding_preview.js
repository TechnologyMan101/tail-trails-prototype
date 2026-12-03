(() => {
  const frame = document.querySelector('[data-branding-preview-frame]');
  const preview = document.querySelector('[data-branding-preview-window]');
  const switcher = document.querySelector('[data-branding-preview-switch]');

  const resize = () => {
    const width = preview.dataset.previewMode === 'mobile' ? 390 : 1100;
    preview.style.width = `${width}px`;
    preview.style.zoom = Math.min(1, frame.clientWidth / width);
  };

  switcher.addEventListener('click', event => {
    const button = event.target.closest('[data-preview-mode]');
    if (!button) return;
    preview.dataset.previewMode = button.dataset.previewMode;
    switcher.querySelectorAll('button').forEach(option => {
      option.setAttribute('aria-pressed', String(option === button));
    });
    resize();
  });
  new ResizeObserver(resize).observe(frame);
  resize();
  switcher.hidden = false;
})();
