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
    let claim;
    let submitting = false;
    let leaving = false;
    let releaseRequest;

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
        claim = send(resuming ? 'renew' : 'acquire');
        const {response, result} = await claim;
        if (leaving) {
          if (response.ok) sendRelease();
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
        claim = null;
        working = false;
      }
    }

    const sendRelease = () => {
      releaseRequest ||= send('release', true).catch(() => {});
      return releaseRequest;
    };

    const release = async (unloading = false) => {
      if (leaving) return;
      clearInterval(timer);
      clearTimeout(acquireRetry);
      leaving = true;
      if (!token) return;
      // A click can happen before the server has finished granting the lease.
      // Wait for that request when we can. On pagehide, queue the release immediately.
      if (!unloading && claim) await claim.catch(() => {});
      if (unloading) {
        try {
          if (navigator.sendBeacon?.(url, requestBody('release'))) return;
        } catch (_) { /* Fall back to a keepalive request. */ }
      }
      return sendRelease();
    };

    retry.addEventListener('click', () => {
      if (permanentLoss) window.location.reload();
      else { conflicts = 0; connect(); }
    });
    form.addEventListener('submit', event => {
      if (leaving || !active || opened() >= expiry) {
        if (!leaving && active) lose();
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
    const hide = () => { if (!submitting) release(true); };
    const navigate = async (event) => {
      if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey ||
          event.shiftKey || event.altKey || submitting || !token) return;
      const link = event.target.closest?.('a[href]');
      if (!link || !link.href || link.hasAttribute('download')) return;
      const target = link.target || document.querySelector('base[target]')?.target;
      if (target && target.toLowerCase() !== '_self') return;
      const destination = new URL(link.href);
      const here = window.location;
      if (destination.origin !== here.origin || !['http:', 'https:'].includes(destination.protocol)) return;
      const samePage = destination.pathname === here.pathname && destination.search === here.search;
      if (samePage && (destination.hash || here.hash || link.getAttribute('href').startsWith('#'))) return;
      event.preventDefault();
      if (leaving) return;
      let timeout;
      try {
        await Promise.race([release(), new Promise(resolve => { timeout = setTimeout(resolve, 1000); })]);
      } finally {
        clearTimeout(timeout);
        window.location.assign(destination.href);
      }
    };
    if (permanentLoss) lose();
    else connect(Boolean(token));
    return {
      form,
      pause: () => {
        clearInterval(timer);
        clearTimeout(acquireRetry);
        leaving = true;
      },
      renew: () => { if (active) connect(true); },
      hide,
      navigate,
      restored: () => { leaving = false; submitting = false; lose(); },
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
  document.addEventListener('click', event => editor?.navigate(event));
  window.addEventListener('pagehide', () => editor?.hide());
  window.addEventListener('pageshow', event => { if (event.persisted) editor?.restored(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) editor?.renew(); });
  initialize();
})();
