(() => {
  const results = document.querySelector('[data-search-results]');
  const viewInput = document.querySelector('[data-search-view-input]');
  const sortInput = document.querySelector('[data-search-sort-input]');
  const clearLink = document.querySelector('[data-search-clear]');
  const message = document.querySelector('[data-search-view-message]');
  if (!results || !message) return;
  const resultsUrl = href => {
    const url = new URL(href);
    url.hash = '';
    return url;
  };
  let pending;
  let renderedUrl = resultsUrl(location.href).href;

  function replacementFocus(active) {
    if (active?.closest('[data-search-sort]')) return '[data-search-sort] select';
    const sortLink = active?.closest('[data-search-sort-link]');
    if (sortLink) return `[data-search-sort-link="${sortLink.dataset.searchSortLink}"]`;
    const reviewNav = active?.closest('[data-review-tab]')?.closest('nav');
    if (reviewNav?.classList.contains('tabs')) return '.tabs [aria-current="page"]';
    if (reviewNav) return '.review-sections [aria-current="page"]';
    return '[aria-current="true"]';
  }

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
      const focusSelector = replacementFocus(document.activeElement);
      results.dispatchEvent(new CustomEvent('results-replacing', {bubbles: true}));
      results.replaceChildren(...next.childNodes);
      if (viewInput) results.dataset.view = viewInput.value = next.dataset.view;
      if (sortInput) results.dataset.sort = sortInput.value = next.dataset.sort;
      if (clearLink) {
        const clearUrl = new URL(clearLink.href);
        clearUrl.searchParams.set('view', next.dataset.view);
        clearLink.href = clearUrl.href;
      }
      if (!restore) history.pushState(null, '', url);
      renderedUrl = url;
      results.dispatchEvent(new CustomEvent('results-updated', {bubbles: true}));
      if (focusWasInResults) results.querySelector(focusSelector)?.focus({preventScroll: true});
      const scroller = document.scrollingElement;
      const maxScroll = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
      window.scrollTo({top: Math.min(scrollTop, maxScroll), behavior: 'instant'});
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
    const link = event.target.closest('[data-search-view], [data-search-sort-link], [data-review-tab]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (link.dataset.searchView && results.dataset.view === link.dataset.searchView) {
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
