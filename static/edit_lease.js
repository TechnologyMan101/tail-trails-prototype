(() => {
  let editor;
  const lostMessage = 'Your editing lock has ended. Copy any unsaved changes, then reload before editing again.';
  const opened = () => performance.now();

  function makeEditor(form, notice) {
    const field = form.elements.edit_lease_token;
    const csrf = form.elements.csrfmiddlewaretoken.value;
    const detail = notice.querySelector('[data-edit-lease-message]');
    const retry = notice.querySelector('[data-edit-lease-retry]');
    const url = form.dataset.editLeaseUrl;
    const branding = form.hasAttribute('data-branding-form');
    let token = field.value;
    let active = false;
    let permanentLoss = form.hasAttribute('data-edit-lease-lost');
    const resumedDocument = Boolean(token) || permanentLoss;
    let expiry = 0;
    let timer;
    let acquireRetry;
    let conflicts = 0;
    let working = false;
    let submitting = false;
    let leaving = false;

    const gates = [...form.querySelectorAll('[data-edit-lease-gate]')];
    if (!gates.length) gates.push(form);
    const unlockForm = () => gates.forEach(gate => { gate.inert = false; });

    const requestBody = action => new URLSearchParams({
      action, token, revision: form.dataset.editLeaseRevision, csrfmiddlewaretoken: csrf,
    });

    async function send(action, keepalive = false) {
      const response = await fetch(url, {
        method: 'POST', body: requestBody(action), keepalive,
        signal: keepalive ? undefined : AbortSignal.timeout(8000),
      });
      const result = await response.json();
      return {response, result};
    }

    function show(message, reload = false) {
      notice.hidden = false;
      detail.textContent = message;
      retry.hidden = !reload && active;
      retry.textContent = reload ? 'Reload editor' : 'Try again';
      if (form.inert && window.location.hash === '#photo-bank') notice.scrollIntoView({block: 'nearest'});
    }

    function lose(message = lostMessage) {
      active = false;
      permanentLoss = true;
      clearInterval(timer);
      field.value = '';
      if (resumedDocument) unlockForm();
      form.querySelectorAll('button[type="submit"], button:not([type])').forEach(
        button => button.setAttribute('aria-disabled', 'true'),
      );
      show(message, true);
    }

    async function connect(resuming = false) {
      if (working || leaving || permanentLoss) return;
      clearTimeout(acquireRetry);
      working = true;
      if (globalThis.isSecureContext === false) {
        show('Open the editor over HTTPS to start an editing lock.', true);
        working = false;
        return;
      }
      try {
        token ||= crypto.randomUUID();
        const {response, result} = await send(resuming ? 'renew' : 'acquire');
        if (leaving) {
          if (response.ok) send('release', true).catch(() => {});
          return;
        }
        if (!response.ok) {
          if (resuming || result.stale) lose(result.error);
          else {
            show(result.error || 'The editor is unavailable. Try again.');
            // A reload can reach the server before the previous page releases its lock.
            if (response.status === 409 && conflicts < 3) {
              conflicts += 1;
              acquireRetry = setTimeout(() => connect(), 250 * conflicts);
            }
          }
          return;
        }
        active = true;
        field.value = token;
        expiry = opened() + result.lease_seconds * 1000;
        unlockForm();
        notice.hidden = true;
        clearInterval(timer);
        timer = setInterval(() => connect(true), 30000);
      } catch (_) {
        if (resuming && opened() >= expiry) lose();
        else if (active) show('The editing lock could not be renewed. Reconnecting…');
        else show('Could not reach the editor. Try again.');
      } finally {
        working = false;
      }
    }

    const release = (unloading = false) => {
      if (leaving) return Promise.resolve();
      clearInterval(timer);
      clearTimeout(acquireRetry);
      leaving = true;
      if (!token) return Promise.resolve();
      if (unloading && navigator.sendBeacon?.(url, requestBody('release'))) return;
      return send('release', true).catch(() => {});
    };

    retry.addEventListener('click', () => {
      if (permanentLoss) window.location.reload();
      else { conflicts = 0; connect(); }
    });
    form.addEventListener('submit', event => {
      if (!active || opened() >= expiry) {
        if (active) lose();
        event.preventDefault();
        event.stopImmediatePropagation();
        return;
      }
      // Native validation responses keep the lease and carry its token forward.
      if (!branding) {
        queueMicrotask(() => { submitting = !event.defaultPrevented; });
      }
    }, true);
    form.addEventListener('edit-lease-lost', () => lose());
    form.querySelectorAll('[data-edit-lease-navigation]').forEach(link => {
      link.addEventListener('click', async event => {
        if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        await Promise.race([release(), new Promise(resolve => setTimeout(resolve, 1000))]);
        window.location.assign(link.href);
      });
    });

    const hide = () => { if (!submitting) release(true); };
    // Branding submits asynchronously, so its reload never needs to carry the old lock.
    if (branding) window.addEventListener('beforeunload', hide);
    if (permanentLoss) lose();
    else connect(Boolean(token));
    return {
      form,
      pause: () => {
        clearInterval(timer);
        clearTimeout(acquireRetry);
        leaving = true;
        if (branding) window.removeEventListener('beforeunload', hide);
      },
      renew: () => { if (active) connect(true); },
      hide,
      restored: () => { leaving = false; lose(); },
    };
  }

  function initialize() {
    const form = document.querySelector('form[data-edit-lease-url]');
    if (editor?.form === form) return;
    editor?.pause();
    editor = null;
    if (!form) return;
    const notice = document.querySelector('[data-edit-lease-notice]');
    if (notice) editor = makeEditor(form, notice);
  }

  window.TailEditLease = {initialize};
  window.addEventListener('pagehide', () => editor?.hide());
  window.addEventListener('pageshow', event => { if (event.persisted) editor?.restored(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) editor?.renew(); });
  initialize();
})();
