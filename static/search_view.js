(() => {
  const results = document.querySelector('[data-search-results]');
  const viewInput = document.querySelector('[data-search-view-input]');
  const sortInput = document.querySelector('[data-search-sort-input]');
  const clearLink = document.querySelector('[data-search-clear]');
  const message = document.querySelector('[data-search-view-message]');
  const resultsUrl = href => {
    const url = new URL(href);
    url.hash = '';
    return url;
  };
  let pending;
  let renderedUrl = resultsUrl(location.href).href;

  async function showView(url, restore = false) {
    pending?.abort();
    pending = null;
    message.hidden = true;
    if (url === renderedUrl) {
      results.removeAttribute('aria-busy');
      return;
    }
    const controller = new AbortController();
    pending = controller;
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
      const focusSelector = document.activeElement?.closest('[data-search-sort]')
        ? '[data-search-sort] select'
        : document.activeElement?.closest('[data-search-sort-link]')
          ? '[data-search-sort-link]'
          : '[aria-current="true"]';
      results.style.minBlockSize = '';
      results.replaceChildren(...next.childNodes);
      // Preserve the scroll range if the new layout is shorter than the viewport position.
      const shortfall = scrollTop + window.innerHeight - document.documentElement.scrollHeight;
      if (shortfall > 0) results.style.minBlockSize = `${Math.ceil(results.getBoundingClientRect().height + shortfall)}px`;
      results.dataset.view = viewInput.value = next.dataset.view;
      if (sortInput) sortInput.value = next.dataset.sort;
      if (clearLink) {
        const clearUrl = new URL(clearLink.href);
        clearUrl.searchParams.set('view', next.dataset.view);
        clearLink.href = clearUrl.href;
      }
      if (!restore) history.pushState(null, '', url);
      renderedUrl = url;
      if (focusWasInResults) results.querySelector(focusSelector)?.focus({preventScroll: true});
      window.scrollTo({top: scrollTop, behavior: 'instant'});
    } catch {
      if (controller.signal.aborted) return;
      if (restore) {
        location.reload();
        return;
      }
      message.textContent = 'Could not update the search results. Try again.';
      message.hidden = false;
    } finally {
      if (pending === controller) {
        pending = null;
        results.removeAttribute('aria-busy');
      }
    }
  }

  results.addEventListener('click', event => {
    const link = event.target.closest('[data-search-view], [data-search-sort-link]');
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
    showView(resultsUrl(link.href).href);
  });
  results.addEventListener('submit', event => {
    const form = event.target.closest('form[data-search-sort]');
    if (!form || event.defaultPrevented) return;
    event.preventDefault();
    const url = resultsUrl(form.action);
    url.search = new URLSearchParams(new FormData(form)).toString();
    showView(url.href);
  });
  window.addEventListener('popstate', () => showView(resultsUrl(location.href).href, true));
})();
