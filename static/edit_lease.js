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
    let token = field.value;
    let active = false;
    let permanentLoss = form.hasAttribute('data-edit-lease-lost');
    const resumedDocument = Boolean(token) || permanentLoss;
    let expiry = 0;
    let timer;
    let working = false;
    let submitting = false;
    let leaving = false;

    const gates = [...form.querySelectorAll('[data-edit-lease-gate]')];
    if (!gates.length) gates.push(form);
    const unlockForm = () => gates.forEach(gate => { gate.inert = false; });

    async function send(action, keepalive = false) {
      const body = new URLSearchParams({
        action, token, revision: form.dataset.editLeaseRevision, csrfmiddlewaretoken: csrf,
      });
      const response = await fetch(url, {
        method: 'POST', body, keepalive,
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
          else show(result.error || 'The editor is unavailable. Try again.');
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

    const release = () => {
      clearInterval(timer);
      leaving = true;
      if (!token) return Promise.resolve();
      return send('release', true).catch(() => {});
    };

    retry.addEventListener('click', () => {
      if (permanentLoss) window.location.reload();
      else connect();
    });
    form.addEventListener('submit', event => {
      if (!active || opened() >= expiry) {
        if (active) lose();
        event.preventDefault();
        event.stopImmediatePropagation();
        return;
      }
      // Native validation responses keep the lease and carry its token forward.
      queueMicrotask(() => { submitting = !event.defaultPrevented; });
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

    if (permanentLoss) lose();
    else connect(Boolean(token));
    return {
      form,
      pause: () => { clearInterval(timer); leaving = true; },
      renew: () => { if (active) connect(true); },
      hide: () => { if (!submitting) release(); },
      restored: () => { leaving = false; lose(); },
    };
  }

  function initialize() {
    const form = document.querySelector('form[data-edit-lease-url]');
    if (editor?.form === form) return;
    editor?.pause();
    editor = null;
    if (!form || form.hasAttribute('data-edit-lease-read-only')) return;
    const notice = document.querySelector('[data-edit-lease-notice]');
    if (notice) editor = makeEditor(form, notice);
  }

  window.TailEditLease = {initialize};
  window.addEventListener('pagehide', () => editor?.hide());
  window.addEventListener('pageshow', event => { if (event.persisted) editor?.restored(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) editor?.renew(); });
  initialize();
})();
