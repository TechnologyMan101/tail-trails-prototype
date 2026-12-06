/* Private image transfers. Progress advances only after the server confirms bytes. */
(() => {
  const paused = () => new DOMException('Upload paused.', 'AbortError');
  const hex = async blob => [...new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer()))]
    .map(byte => byte.toString(16).padStart(2, '0')).join('');

  const jsonRequest = (url, {method = 'GET', body = null, csrf, signal, headers = {}, timeout = 60000} = {}) => new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(paused());
    const xhr = new XMLHttpRequest();
    const fail = (message, status = 0) => reject(Object.assign(new Error(message), {status}));
    xhr.open(method, url);
    xhr.timeout = timeout;
    xhr.setRequestHeader('Accept', 'application/json');
    if (csrf) xhr.setRequestHeader('X-CSRFToken', csrf);
    Object.entries(headers).forEach(([key, value]) => xhr.setRequestHeader(key, String(value)));
    const abort = () => xhr.abort();
    const cleanup = () => signal?.removeEventListener('abort', abort);
    signal?.addEventListener('abort', abort, {once: true});
    xhr.onload = () => {
      cleanup();
      const status = xhr.status;
      if (xhr.responseURL && new URL(xhr.responseURL).pathname.endsWith('/login')) {
        return fail('Sign in again, return to this form, and reselect the same photos to resume.', 401);
      }
      let data;
      try { data = JSON.parse(xhr.responseText); }
      catch (_) {
        if (status === 403) return fail('Reload this form, then reselect the same files to retry.', 403);
        if (status === 413) return fail('The server rejected the upload request as too large.', 413);
        return fail('We couldn’t confirm the upload. Please try again.', status);
      }
      if (status >= 200 && status < 300) resolve(data);
      else fail(data.error || 'We couldn’t complete the upload. Please try again.', status);
    };
    xhr.onerror = () => { cleanup(); fail('The connection was interrupted.'); };
    xhr.ontimeout = () => { cleanup(); fail('The upload request timed out.'); };
    xhr.onabort = () => { cleanup(); reject(paused()); };
    xhr.send(body);
  });

  const transient = error => !error.status || (error.status >= 500 && error.status !== 507) || error.status === 429;
  const retry = async (fn, {signal, onRetry = () => {}} = {}) => {
    for (let attempt = 0; ; attempt++) {
      if (signal?.aborted) throw paused();
      try { return await fn(attempt); }
      catch (error) {
        if (error.name === 'AbortError' || !transient(error) || attempt >= 3) throw error;
        onRetry(attempt + 1);
        await new Promise(resolve => setTimeout(resolve, 500 * 2 ** attempt));
      }
    }
  };

  const memory = new Map();
  const fileDigests = new WeakMap();
  function fileDigest(file) {
    if (!fileDigests.has(file)) fileDigests.set(file, hex(file));
    return fileDigests.get(file);
  }

  async function checkPhotoDuplicates(files, {url, excludeBank, csrf, signal}) {
    const entries = [];
    const seen = new Set();
    for (const file of files) {
      if (signal?.aborted) throw paused();
      const sha256 = await fileDigest(file);
      if (!seen.has(sha256)) {
        seen.add(sha256);
        entries.push({file, size: file.size, sha256});
      }
    }
    let matches = new Set();
    let checkFailed = false;
    if (url && entries.length) {
      try {
        const response = await jsonRequest(url, {
          method: 'POST', csrf, signal, timeout: 8000,
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            files: entries.map(({size, sha256}) => ({size, sha256})),
            exclude_bank: excludeBank,
          }),
        });
        matches = new Set(response.duplicates);
      } catch (error) {
        if (error.name === 'AbortError') throw error;
        checkFailed = true;
      }
    }
    const kept = entries.filter((_, index) => !matches.has(index)).map(entry => entry.file);
    return {files: kept, skipped: files.length - kept.length, checkFailed};
  }
  function readCache(key) {
    try { return memory.get(key) || JSON.parse(localStorage.getItem(key) || 'null'); }
    catch (_) { return memory.get(key); }
  }
  function writeCache(key, value) {
    memory.set(key, value);
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* Same-page retry remains available. */ }
  }
  function removeCache(key) {
    memory.delete(key);
    try { localStorage.removeItem(key); } catch (_) { /* Storage may be disabled. */ }
  }

  async function describeSelection(files, purpose, scope, signal) {
    const owner = document.body.dataset.uploadOwner;
    const signedFiles = [];
    for (const file of files) {
      if (signal?.aborted) throw paused();
      const digest = await fileDigest(file);
      signedFiles.push({file, signature: JSON.stringify([file.name, file.size, digest])});
    }
    const signatures = signedFiles.map(entry => entry.signature);
    const fingerprint = await hex(new Blob([JSON.stringify([...signatures].sort())]));
    const key = `tailtrails-upload:v2:${owner}:${purpose}:${scope}:${fingerprint}`;
    const cached = readCache(key);
    // Match a reselected set in the original order so bytes go to the correct server slots.
    const matched = cached?.order?.map(signature => signedFiles.find(entry => entry.signature === signature)?.file);
    return {key, cached, order: matched?.every(Boolean) ? cached.order : signatures, files: matched?.every(Boolean) ? matched : files};
  }

  async function checkResume(files, {scope = location.pathname} = {}) {
    const {key, cached} = await describeSelection(files, 'photos', scope);
    if (!cached) return null;
    try {
      const state = await jsonRequest(`/uploads/${cached.id}`);
      const confirmed = state.files.reduce((sum, file) => sum + file.offset, 0);
      if (state.state !== 'consumed' && confirmed > 0) {
        const total = state.files.reduce((sum, file) => sum + file.size, 0);
        return {confirmed, total};
      }
    } catch (error) {
      if (error.status === 410 && !cached.starting) removeCache(key);
    }
    return null;
  }

  async function uploadFiles(files, {purpose = 'photos', scope = location.pathname, csrf, onProgress = () => {}, signal, discardOnAbort = false, allowConsumedToken = null} = {}) {
    if (!files.length) throw new Error('Choose at least one image.');
    const selection = await describeSelection(files, purpose, scope, signal);
    const {key, cached, order} = selection;
    files = selection.files;
    let state, serverOffset = 0, id = cached?.id || crypto.randomUUID();
    const total = files.reduce((sum, file) => sum + file.size, 0);
    const notify = (extra = {}) => onProgress({
      confirmed: state?.files.reduce((sum, file) => sum + file.offset, 0) || 0,
      total,
      remainingSeconds: state ? Math.max(0, (Date.parse(state.expires_at) - Date.now() - serverOffset) / 1000) : null,
      ...extra,
    });
    const retryOptions = {signal, onRetry: number => notify({retry: number})};
    const status = () => jsonRequest(`/uploads/${id}`, {signal});
    const discard = () => {
      removeCache(key);
      jsonRequest(`/uploads/${id}/discard`, {method: 'POST', csrf}).catch(() => {});
    };

    try {
      if (cached) {
        try { state = await retry(status, retryOptions); }
        catch (error) {
          if (error.status !== 410) throw error;
          if (!cached.starting) id = crypto.randomUUID();
        }
      }
      if (state?.state === 'consumed' && state.id !== allowConsumedToken) {
        state = null;
        id = crypto.randomUUID();
      }
      if (!state) {
        // Persist the ID before sending Start so a lost response can be recovered.
        writeCache(key, {id, order, starting: true});
        state = await retry(() => jsonRequest('/uploads/start', {
          method: 'POST', csrf, signal, headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({id, purpose, files: files.map(({name, size, type}) => ({name, size, type}))}),
        }), retryOptions);
      }
      serverOffset = Date.parse(state.server_now) - Date.now();
      writeCache(key, {id, order});
      notify();
      if (state.state === 'consumed') return {...state, token: id};

      for (let i = 0; i < files.length && state.state === 'open'; i++) {
        const file = files[i];
        while (state.files[i].offset < file.size) {
          if (signal?.aborted) throw paused();
          const {offset, id: partId} = state.files[i];
          const blob = file.slice(offset, offset + state.chunk_size);
          const checksum = await hex(blob);
          await retry(async attempt => {
            if (attempt) {
              state = await status();
              if (state.files[i].offset > offset) return;
            }
            try {
              const result = await jsonRequest(`/uploads/${id}/files/${partId}`, {
                method: 'POST', csrf, signal, body: blob,
                headers: {'Upload-Offset': offset, 'Upload-Checksum': checksum, 'Content-Type': 'application/octet-stream'},
              });
              state.files[i].offset = result.offset;
            } catch (error) {
              if (error.status !== 409) throw error;
              // A competing retry may have committed this range. Preserve the transfer either way.
              state = await status();
              if (state.files[i].offset <= offset) throw error;
            }
          }, retryOptions);
          notify();
        }
      }
      notify({processing: true});
      try {
        state = await retry(() => jsonRequest(`/uploads/${id}/complete`, {method: 'POST', csrf, signal}), retryOptions);
      } catch (error) {
        // Confirmed bad image bytes cannot become valid by retrying.
        if (error.status === 400) discard();
        throw error;
      }
      notify();
      return {...state, token: id};
    } catch (error) {
      if (error.status === 410) removeCache(key);
      if (error.name === 'AbortError' && discardOnAbort) discard();
      throw error;
    }
  }
  window.TailUploads = {uploadFiles, checkResume, checkPhotoDuplicates, jsonRequest, retry};
})();
