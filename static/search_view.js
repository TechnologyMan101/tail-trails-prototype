(() => {
  const results = document.querySelector('[data-search-results]');
  const viewInput = document.querySelector('[data-search-view-input]');
  const clearLink = document.querySelector('[data-search-clear]');
  const message = document.querySelector('[data-search-view-message]');
  let pending;
  let renderedUrl = location.href;

  async function showView(url, restore = false) {
    pending?.abort();
    if (url === renderedUrl) {
      results.removeAttribute('aria-busy');
      return;
    }
    const controller = new AbortController();
    pending = controller;
    message.hidden = true;
    results.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(url, {signal: controller.signal});
      if (!response.ok || response.redirected) throw new Error('Results unavailable');
      const next = new DOMParser().parseFromString(await response.text(), 'text/html')
        .querySelector('[data-search-results]');
      if (!next) throw new Error('Results unavailable');
      if (controller.signal.aborted) return;
      const focusWasInResults = results.contains(document.activeElement);
      const scrollTop = window.scrollY;
      results.style.minBlockSize = '';
      results.replaceChildren(...next.childNodes);
      // Preserve the scroll range if the new layout is shorter than the viewport position.
      const shortfall = scrollTop + window.innerHeight - document.documentElement.scrollHeight;
      if (shortfall > 0) results.style.minBlockSize = `${Math.ceil(results.getBoundingClientRect().height + shortfall)}px`;
      results.dataset.view = viewInput.value = next.dataset.view;
      if (clearLink) {
        const clearUrl = new URL(clearLink.href);
        clearUrl.searchParams.set('view', next.dataset.view);
        clearLink.href = clearUrl.href;
      }
      if (!restore) history.pushState(null, '', url);
      renderedUrl = url;
      if (focusWasInResults) results.querySelector('[aria-current="true"]')?.focus({preventScroll: true});
      window.scrollTo({top: scrollTop, behavior: 'instant'});
    } catch {
      if (controller.signal.aborted) return;
      if (restore) {
        location.reload();
        return;
      }
      message.textContent = 'Could not change the result layout. Try again.';
      message.hidden = false;
    } finally {
      if (pending === controller) {
        pending = null;
        results.removeAttribute('aria-busy');
      }
    }
  }

  results.addEventListener('click', event => {
    const link = event.target.closest('[data-search-view]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (results.dataset.view === link.dataset.searchView) {
      pending?.abort();
      pending = null;
      results.removeAttribute('aria-busy');
      message.hidden = true;
      return;
    }
    showView(link.href);
  });
  window.addEventListener('popstate', () => showView(location.href, true));
})();
