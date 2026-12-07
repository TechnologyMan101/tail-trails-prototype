/* Shared upload-photo viewer. Fetches one authorized item across list pages. */
(() => {
  function initialize(dialog) {
    if (dialog._viewer) return dialog._viewer;

    const find = selector => dialog.querySelector(selector);
    const image = find('[data-viewer-image]');
    const missing = find('[data-viewer-unavailable]');
    const position = find('[data-viewer-position]');
    const caption = find('[data-viewer-caption]');
    const previous = find('[data-viewer-previous]');
    const next = find('[data-viewer-next]');
    let base, opener, request, start;
    let index = -1;
    let total = 0;
    let generation = 0;

    function unavailable(text) {
      image.hidden = true;
      missing.hidden = false;
      missing.textContent = text;
    }

    const canNavigate = () => total > 1 || (total === 1 && index < 0);
    function updateControls() {
      previous.disabled = next.disabled = !canNavigate();
      if (!total) position.textContent = 'Image unavailable';
      else if (index < 0) position.textContent = `Image removed · ${total} remaining`;
      else position.textContent = `${index + 1} / ${total}`;
    }

    async function load(target) {
      request?.abort();
      request = new AbortController();
      const ticket = ++generation;
      unavailable('Loading photo…');
      const url = new URL(base, location.href);
      url.searchParams.delete('photo');
      url.searchParams.delete('index');
      for (const [key, value] of Object.entries(target)) {
        url.searchParams.set(key, String(value));
      }
      try {
        const response = await fetch(url, {
          signal: request.signal,
          cache: 'no-store',
          headers: {Accept: 'application/json'},
        });
        const data = await response.json();
        if (ticket !== generation || !dialog.open) return;
        if (!response.ok) {
          if (typeof data.total === 'number') {
            total = data.total;
            index = -1;
          }
          updateControls();
          unavailable(data.error || 'Photo could not be loaded. Close and try again.');
          return;
        }
        index = data.index;
        total = data.total;
        caption.textContent = data.caption;
        updateControls();
        if (!data.src) {
          unavailable('Image no longer available');
          return;
        }
        image.onload = () => {
          if (ticket !== generation) return;
          missing.hidden = true;
          image.hidden = false;
        };
        image.onerror = () => {
          if (ticket === generation) unavailable('Image no longer available');
        };
        image.alt = data.caption;
        image.src = data.src;
      } catch (error) {
        if (error.name !== 'AbortError' && ticket === generation) {
          updateControls();
          unavailable('We couldn’t load the photo. Close the viewer and try again. If your session expired, sign in first.');
        }
      }
    }

    function step(direction) {
      if (canNavigate()) load({index: index < 0 ? Math.min(direction, 0) : index + direction});
    }

    previous.addEventListener('click', () => step(-1));
    next.addEventListener('click', () => step(1));
    find('[data-viewer-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener('keydown', event => {
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        step(event.key === 'ArrowLeft' ? -1 : 1);
      }
    });
    const stage = find('[data-viewer-stage]');
    stage.addEventListener('pointerdown', event => {
      start = {x: event.clientX, y: event.clientY};
    });
    stage.addEventListener('pointercancel', () => { start = null; });
    stage.addEventListener('pointerup', event => {
      if (!start) return;
      const x = event.clientX - start.x;
      const y = event.clientY - start.y;
      start = null;
      if (Math.abs(x) > 50 && Math.abs(x) > Math.abs(y)) step(x < 0 ? 1 : -1);
    });
    dialog.addEventListener('close', () => {
      generation++;
      request?.abort();
      start = null;
      image.onload = image.onerror = null;
      image.removeAttribute('src');
      document.documentElement.classList.remove('lightbox-open');
      opener?.focus();
    });
    dialog._viewer = {
      open(button) {
        base = button.dataset.photoViewerUrl;
        opener = button;
        total = 0;
        index = -1;
        caption.textContent = 'Photo';
        updateControls();
        if (!dialog.open) dialog.showModal();
        document.documentElement.classList.add('lightbox-open');
        load({photo: button.dataset.photoId});
      },
    };
    return dialog._viewer;
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('[data-photo-open]');
    if (!button) return;
    const dialog = document.querySelector('[data-upload-photo-viewer]');
    if (!dialog) return;
    event.preventDefault();
    initialize(dialog).open(button);
  });
})();
