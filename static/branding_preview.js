(() => {
  const frame = document.querySelector('[data-branding-preview-frame]');
  const preview = document.querySelector('[data-branding-preview-window]');
  const switcher = document.querySelector('[data-branding-preview-switch]');
  const content = document.querySelector('[data-branding-preview-content]');
  const inline = document.querySelector('[data-branding-preview-inline]');
  const dialog = document.querySelector('[data-branding-preview-dialog]');
  const expand = document.querySelector('[data-branding-preview-expand]');
  const close = document.querySelector('[data-branding-preview-close]');

  const resize = () => {
    const available = frame.clientWidth;
    if (!available) return;
    const width = preview.dataset.previewMode === 'mobile' ? 390 : 1100;
    preview.style.width = `${width}px`;
    const scale = Math.min(1, available / width);
    // Scale the painted preview, not its layout or container-query width.
    const height = Math.ceil(preview.offsetHeight * scale);
    preview.style.transform = `scale(${scale})`;
    preview.style.left = `${Math.max(0, (available - width * scale) / 2)}px`;
    frame.style.height = `${height}px`;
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
  let scheduled;
  const scheduleResize = () => {
    if (scheduled !== undefined) return;
    scheduled = requestAnimationFrame(() => {
      scheduled = undefined;
      resize();
    });
  };
  if (typeof ResizeObserver === 'function') {
    const observer = new ResizeObserver(scheduleResize);
    observer.observe(frame);
    observer.observe(preview);
  }
  preview.addEventListener('load', scheduleResize, true);
  window.addEventListener('resize', scheduleResize);
  window.visualViewport?.addEventListener('resize', scheduleResize);
  const defaultMode = window.matchMedia('(max-width:680px)').matches ? 'mobile' : 'desktop';
  switcher.querySelector(`[data-preview-mode="${defaultMode}"]`).click();
  resize();
  switcher.hidden = false;

  expand.addEventListener('click', () => {
    dialog.append(content);
    dialog.showModal();
    resize();
    dialog.scrollTop = 0;
  });
  close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    inline.append(content);
    resize();
    expand.focus({preventScroll: true});
  });
  expand.hidden = false;
})();
