const $ = (selector, context = document) => context.querySelector(selector);
const $$ = (selector, context = document) => [...context.querySelectorAll(selector)];

const centerCurrentNavigation = () => {
  const sidebar = $('.sidebar');
  const active = sidebar && $('[aria-current="page"]', sidebar);
  if (!active || sidebar.scrollWidth <= sidebar.clientWidth) return;
  const item = active.getBoundingClientRect();
  const strip = sidebar.getBoundingClientRect();
  sidebar.scrollLeft += item.left + item.width / 2 - (strip.left + strip.width / 2);
};
if ($('.sidebar')) {
  centerCurrentNavigation();
  window.addEventListener('pageshow', centerCurrentNavigation);
  document.fonts?.ready.then(centerCurrentNavigation);
}

// Delegate to the live document so validation responses keep common controls.
document.addEventListener('pointerdown', (event) => {
  $$('.user-menu[open]').forEach((menu) => { if (!menu.contains(event.target)) menu.open = false; });
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape') $$('.user-menu[open]').forEach((menu) => { menu.open = false; $('summary', menu)?.focus(); });
  skipPhoneSeparators(event);
});
const initializePasswordControls = () => $$('input[type=password]').forEach((input) => {
  if (input.dataset.passwordEnhanced) return;
  input.dataset.passwordEnhanced = 'true';
  const wrapper = document.createElement('span'); wrapper.className = 'password-control';
  input.before(wrapper); wrapper.append(input);
  const button = document.createElement('button'); button.type = 'button'; button.className = 'password-toggle';
  const label = input.labels?.[0]?.textContent.replace(/:$/, '') || 'password';
  // Both labels size the button. The hidden label is decorative.
  for (const action of ['Show', 'Hide']) {
    const text = document.createElement('span');
    text.textContent = action;
    text.setAttribute('aria-hidden', 'true');
    button.append(text);
  }
  button.setAttribute('aria-label', `Show ${label}`); button.setAttribute('aria-pressed', 'false');
  button.addEventListener('click', () => {
    const reveal = input.type === 'password'; input.type = reveal ? 'text' : 'password';
    button.setAttribute('aria-label', `${reveal ? 'Hide' : 'Show'} ${label}`);
    button.setAttribute('aria-pressed', String(reveal));
  });
  wrapper.append(button);
});
initializePasswordControls();

function phoneDigits(value) {
  return value.replace(/[^0-9]/g, '');
}

document.addEventListener('input', (event) => {
  const input = event.target;
  if (input.dataset?.phoneInput === undefined || event.isComposing) return;
  const digitsBeforeCaret = phoneDigits(input.value.slice(0, input.selectionStart)).length;
  const digits = phoneDigits(input.value).slice(0, 10);
  let formatted = digits;
  if (digits.length > 3) formatted = '(' + digits.slice(0, 3) + ') ' + digits.slice(3, 6);
  if (digits.length > 6) formatted += '-' + digits.slice(6);
  if (formatted === input.value) return;
  input.value = formatted;
  let caret = 0;
  while (caret < formatted.length && phoneDigits(formatted.slice(0, caret)).length < digitsBeforeCaret) caret++;
  input.setSelectionRange(caret, caret);
});

function skipPhoneSeparators(event) {
  const input = event.target;
  if (input?.dataset?.phoneInput === undefined || input.selectionStart !== input.selectionEnd) return;
  if (event.key !== 'Backspace' && event.key !== 'Delete') return;
  // Skip formatting marks so editing removes the next digit in that direction.
  const original = input.selectionStart;
  const step = event.key === 'Backspace' ? -1 : 1;
  let caret = original;
  let index = step < 0 ? caret - 1 : caret;
  while (index >= 0 && index < input.value.length && !/[0-9]/.test(input.value[index])) {
    caret += step;
    index += step;
  }
  if (caret !== original) input.setSelectionRange(caret, caret);
}

const userEditor = $('[data-user-editor]');
if (userEditor) {
  const role = $('[name="role"]', userEditor);
  const total = $('[name="total_volunteer_hours"]', userEditor);
  const syncHoursVisibility = () => { if (total) { total.disabled = role.value !== 'Volunteer'; total.closest('p').hidden = total.disabled; } };
  role.addEventListener('change', syncHoursVisibility);
  syncHoursVisibility();
}

// Preserve the photo slot and its caption when a stored or remote image is missing.
const photoImageSelector = '.photo-preview-button img,.result-thumb,.animal-photo img,.gallery-main img,.gallery-thumb img,.gallery-lightbox img,.summary-card>img';
const showUnavailablePhoto = (photo) => {
  if (!(photo instanceof HTMLImageElement) || !photo.matches(photoImageSelector)) return;
  if (photo.nextElementSibling?.classList.contains('photo-unavailable')) return;
  const placeholder = document.createElement('span');
  placeholder.className = 'photo-unavailable';
  placeholder.setAttribute('role', 'img');
  placeholder.setAttribute('aria-label', `Photo unavailable. ${photo.alt || ''}`.trim());
  const icon = document.createElement('span');
  icon.className = 'photo-unavailable-icon';
  icon.setAttribute('aria-hidden', 'true');
  const imageIcon = $('#unavailable-photo-icon');
  if (imageIcon) icon.append(imageIcon.content.cloneNode(true));
  const label = document.createElement('span');
  label.textContent = 'Image no longer available';
  placeholder.append(icon, label);
  photo.hidden = true;
  photo.after(placeholder);
};
document.addEventListener('error', (event) => showUnavailablePhoto(event.target), true);
document.addEventListener('load', (event) => {
  const photo = event.target;
  if (photo instanceof HTMLImageElement && photo.matches(photoImageSelector) && photo.naturalWidth) {
    if (photo.nextElementSibling?.classList.contains('photo-unavailable')) {
      photo.nextElementSibling.remove();
      photo.hidden = false;
    }
  }
}, true);
$$(photoImageSelector).forEach((photo) => {
  if (photo.complete && !photo.naturalWidth) showUnavailablePhoto(photo);
});

const gallery = $('[data-gallery]');
if (gallery) {
  const main = $('[data-gallery-main]', gallery);
  const opener = $('[data-gallery-open]', gallery);
  const thumbs = $$('.gallery-thumb', gallery);
  const dialog = $('[data-gallery-dialog]');
  const position = $('[data-gallery-position]', gallery);
  const dialogPosition = dialog?.querySelector('[data-gallery-dialog-position]');
  const dialogHelp = dialog?.querySelector('[data-gallery-dialog-help]');
  const items = thumbs.length
    ? thumbs.map((thumb) => ({src: thumb.dataset.gallerySrc, alt: thumb.dataset.galleryAlt}))
    : main ? [{src: main.src, alt: main.alt}] : [];
  let index = 0;

  const select = (requestedIndex) => {
    if (!items.length) return;
    index = (requestedIndex + items.length) % items.length;
    if (main) {
      main.src = items[index].src;
      main.alt = items[index].alt;
    }
    if (position) position.textContent = String(index + 1);
    if (dialogPosition) dialogPosition.textContent = `Photo ${index + 1} of ${items.length}`;
    thumbs.forEach((thumb, thumbIndex) => thumb.classList.toggle('active', thumbIndex === index));
    const lightboxImage = dialog ? $('[data-gallery-lightbox]', dialog) : null;
    if (lightboxImage) {
      lightboxImage.src = items[index].src;
      lightboxImage.alt = items[index].alt;
    }
  };

  thumbs.forEach((thumb, thumbIndex) => thumb.addEventListener('click', () => select(thumbIndex)));
  $('[data-gallery-inline-prev]', gallery)?.addEventListener('click', () => select(index - 1));
  $('[data-gallery-inline-next]', gallery)?.addEventListener('click', () => select(index + 1));
  opener?.addEventListener('click', () => {
    if (!dialog) return;
    select(index);
    dialog.showModal();
    document.documentElement.classList.add('lightbox-open');
  });
  if (dialog) {
    $('[data-gallery-close]', dialog)?.addEventListener('click', () => dialog.close());
    const previous = $('[data-gallery-prev]', dialog);
    const next = $('[data-gallery-next]', dialog);
    previous.hidden = next.hidden = dialogHelp.hidden = items.length < 2;
    previous.addEventListener('click', () => select(index - 1));
    next.addEventListener('click', () => select(index + 1));
    let touchStart = null;
    dialog.addEventListener('touchstart', (event) => {
      touchStart = event.touches.length === 1 ? event.touches[0] : null;
    }, {passive: true});
    dialog.addEventListener('touchcancel', () => { touchStart = null; });
    dialog.addEventListener('touchend', (event) => {
      if (!touchStart || items.length < 2) return;
      const end = event.changedTouches[0];
      const dx = end.clientX - touchStart.clientX;
      const dy = end.clientY - touchStart.clientY;
      touchStart = null;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.4) {
        select(index + (dx < 0 ? 1 : -1));
      }
    }, {passive: true});
    dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener('close', () => document.documentElement.classList.remove('lightbox-open'));
    document.addEventListener('keydown', (event) => {
      if (!dialog.open || items.length < 2) return;
      if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
        event.preventDefault();
        select(index + (event.key === 'ArrowRight' ? 1 : -1));
      }
    });
  }
}

// Apply the same unsigned input behavior to animal, activity and total-hour forms.
const initializeUnsignedNumbers = (context = document) => {
  $$('[data-nonnegative-decimal]', context).forEach((input) => {
    if (input.dataset.unsignedInitialized === 'true') return;
    input.dataset.unsignedInitialized = 'true';
    const valid = () => { const precision = Number(input.dataset.nonnegativeDecimal); return precision ? new RegExp(`^\\d*(?:\\.\\d{0,${precision}})?$`) : /^\d*$/; };
    let previous = valid().test(input.value) ? input.value : '';
    input.addEventListener('unsignedprecisionchange', () => { previous = valid().test(input.value) ? input.value : ''; });
    input.addEventListener('beforeinput', (event) => {
      if (event.data && (/[-+eE]/.test(event.data) || (!Number(input.dataset.nonnegativeDecimal) && event.data.includes('.')))) event.preventDefault();
    });
    input.addEventListener('input', () => {
      if (valid().test(input.value)) previous = input.value;
      else input.value = previous;
    });
    input.addEventListener('blur', () => {
      if (input.value === '.') input.value = '';
      else if (input.value) input.value = input.value.replace(/^\./, '0.').replace(/\.$/, '');
      previous = input.value;
    });
  });
};
initializeUnsignedNumbers();

const initializePhotoEditor = (photoEditor) => {
  if (!photoEditor || photoEditor.dataset.uploadInitialized === 'true') return;
  photoEditor.dataset.uploadInitialized = 'true';
  initializeUnsignedNumbers(photoEditor);
  const animalValue = (name) => {
    const control = $(`[name="${name}"]`, photoEditor);
    return control?.type === 'checkbox' ? control.checked : control?.value;
  };
  const setAnimalField = (name, active, {required = false, grey = false} = {}) => {
    const row = $(`[data-animal-field="${name}"]`, photoEditor);
    if (!row) return;
    row.hidden = !active && !grey;
    row.classList.toggle('inactive-field', !active && grey);
    const label = $('label', row);
    if (label) label.textContent = label.textContent.replace(/\s*\*$/, '') + (active && required ? ' *' : '');
    $$('input,select,textarea', row).forEach((control) => {
      control.disabled = !active;
      control.required = active && required;
    });
  };
  const syncAnimalFields = () => {
    const stray = animalValue('intake_type') === 'Stray';
    setAnimalField('intake_location', stray, {required: true});
    setAnimalField('previous_owner', animalValue('intake_type') === 'Owner Surrender');
    const kennel = animalValue('held_at') === 'Kennel';
    const foster = animalValue('held_at') === 'Foster Home';
    ['kennel_location', 'kennel_id'].forEach((name) => setAnimalField(name, kennel, {required: true}));
    ['foster_phone', 'foster_email'].forEach((name) => setAnimalField(name, foster, {required: true}));
    setAnimalField('foster_caregiver', foster);
    setAnimalField('microchip', Boolean(animalValue('has_microchip')), {grey: true, required: true});
    const nursing = animalValue('spay_status') === 'Nursing';
    setAnimalField('litter_size', nursing, {required: true});
    ['litter_dob', 'litter_weaning_date'].forEach((name) => setAnimalField(name, nursing));
    for (const [name, active] of [['kennel', kennel], ['foster', foster], ['litter', nursing]]) {
      const section = $(`[data-animal-section="${name}"]`, photoEditor);
      if (section) section.hidden = !active;
    }
    setAnimalField('leash_skills', ['Dog', 'Cat'].includes(animalValue('species')));
  };
  ['intake_type', 'held_at', 'has_microchip', 'spay_status', 'species'].forEach((name) => {
    $(`[name="${name}"]`, photoEditor)?.addEventListener('change', syncAnimalFields);
  });
  syncAnimalFields();
  $$('[data-chip-input]', photoEditor).forEach((input) => {
    const pool = JSON.parse(input.dataset.chipSuggestions || '[]');
    const selected = document.createElement('div'); selected.className = 'selected-chips';
    selected.setAttribute('aria-label', `Selected ${input.name}`);
    const details = document.createElement('div'); details.className = 'suggestion-picker';
    const summary = document.createElement('div'); summary.className = 'suggestion-heading';
    const heading = document.createElement('span'); heading.textContent = input.name === 'breed' ? 'Breed suggestions' : 'Coat pattern suggestions';
    const count = document.createElement('span'); count.className = 'suggestion-count'; count.setAttribute('aria-live', 'polite'); summary.append(heading, count);
    const filter = document.createElement('input'); filter.type = 'search'; filter.placeholder = 'Search suggestions or enter a custom value'; filter.setAttribute('aria-label', `Search ${input.name} suggestions or enter a custom value`);
    const options = document.createElement('div'); options.className = 'suggestion-chips';
    const empty = document.createElement('p'); empty.className = 'suggestion-empty'; empty.setAttribute('role', 'status');
    const add = document.createElement('button'); add.type = 'button'; add.className = 'button ghost compact';
    details.append(summary, filter, options, empty, add); input.after(selected, details);
    filter.id = input.id; input.id = `${input.id}_values`;
    input.type = 'hidden';
    const values = () => [...new Set(input.value.split(',').map((s) => s.trim()).filter(Boolean))];
    const toggle = (value) => {
      const current = values();
      input.value = current.includes(value) ? current.filter((s) => s !== value).join(', ') : [...current, value].join(', ');
      input.dispatchEvent(new Event('input', {bubbles: true}));
    };
    const refresh = () => {
      const current = values(); selected.replaceChildren();
      current.forEach((value) => {
        const chip = document.createElement('button'); chip.type = 'button'; chip.className = 'selected-chip'; chip.textContent = value;
        const removeIcon = $('#remove-chip-icon');
        if (removeIcon) chip.append(' ', removeIcon.content.cloneNode(true));
        chip.setAttribute('aria-label', `Remove ${value}`); chip.addEventListener('click', () => { toggle(value); filter.focus(); }); selected.append(chip);
      });
      $$('button', options).forEach((button) => {
        button.setAttribute('aria-pressed', String(current.includes(button.textContent)));
        button.hidden = !button.textContent.toLowerCase().includes(filter.value.toLowerCase());
      });
      const total = $$('button', options).length;
      const shown = $$('button', options).filter((button) => !button.hidden).length;
      count.textContent = `${shown} / ${total}`;
      const query = filter.value.trim();
      empty.hidden = shown > 0;
      empty.textContent = query ? 'No matching suggestions. You can add this as a custom value.' : 'No predefined suggestions for this species. Type a custom value above.';
      add.hidden = !query || shown > 0;
      add.disabled = current.some((value) => value.toLowerCase() === query.toLowerCase());
      add.textContent = add.disabled ? `“${query}” is already selected` : `Add “${query}”`;
    };
    const updatePool = () => {
      const suggestions = Array.isArray(pool) ? pool : (pool[animalValue('species')] || []);
      options.replaceChildren();
      suggestions.forEach((value) => {
        const button = document.createElement('button'); button.type = 'button'; button.textContent = value;
        button.addEventListener('click', () => toggle(value)); options.append(button);
      });
      refresh();
    };
    add.addEventListener('click', () => { const value = filter.value.trim(); if (value && !add.disabled) { toggle(value); filter.value = ''; refresh(); filter.focus(); } });
    filter.addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); if (!add.hidden && !add.disabled) add.click(); } });
    input.addEventListener('input', refresh); filter.addEventListener('input', refresh);
    $('[name="species"]', photoEditor)?.addEventListener('change', updatePool);
    updatePool();
  });
  const statusSelect = $('[name="status"]', photoEditor);
  const deceasedSection = $('[data-deceased-confirmation]', photoEditor);
  if (statusSelect && deceasedSection) {
    const syncDeceasedFields = () => {
      const selected = statusSelect.value === 'Deceased';
      deceasedSection.hidden = !selected;
      $$('input,textarea', deceasedSection).forEach((control) => {
        control.disabled = !selected;
        control.required = selected;
      });
    };
    statusSelect.addEventListener('change', syncDeceasedFields);
    syncDeceasedFields();
  }
  $('[data-animal-errors]', photoEditor)?.focus();
  const coverChoices = $$('[name="primary_photo"]', photoEditor);
  const removeChoices = $$('[name="remove_photo"]', photoEditor);
  const publishChoices=$$('[name="publish_photo"]',photoEditor);
  const updatePublished=()=>{
    const chosen=publishChoices.filter(choice=>choice.checked);
    publishChoices.forEach(choice=>choice.setCustomValidity(''));
    if(chosen.length>5)chosen[0].setCustomValidity('Select no more than five public photos.');
    const count=$('[data-public-selection-count]',photoEditor);if(count)count.textContent=`${chosen.length} of 5 public photo slots selected.`;
  };
  publishChoices.forEach(choice=>choice.addEventListener('change',()=>{if(!choice.checked){const cover=$(`[name="primary_photo"][value="${choice.value}"]`,photoEditor);if(cover)cover.checked=false;}updatePublished();}));
  updatePublished();

  const photoInput = $('[name="photos"]', photoEditor);
  const uploadToken = $('[name="upload_token"]', photoEditor);
  const stagedBox = $('[data-staged-upload]', photoEditor);
  const discardButton = $('[data-discard-transfer]', photoEditor);
  const discardStatus = $('[data-discard-transfer-status]', photoEditor);
  const selectionMessage = $('[data-file-selection-message]', photoEditor);

  const formatBytes = (bytes) => {
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KiB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
  };
  let selectionController;
  let photoSelection;
  let discardingPhotos = false;
  let submittingPhotos = false;
  const csrf = $('[name="csrfmiddlewaretoken"]', photoEditor)?.value;
  const skippedInput = $('[name="photo_duplicates_skipped"]', photoEditor);
  const updateSelectionMessage = () => {
    selectionController?.abort();
    selectionController = new AbortController();
    const {signal} = selectionController;
    photoSelection = null;
    if (!photoInput || !selectionMessage || photoInput.disabled || !window.crypto?.subtle) return;
    const files = [...photoInput.files];
    if (!files.length) {
      selectionMessage.textContent = 'No new photos selected.';
      return;
    }
    const maximum = Number(photoEditor.dataset.maxFiles);
    const maxBytes = Number(photoEditor.dataset.maxPhotoBytes);
    if (files.length > maximum || files.some(file => !file.size || file.size > maxBytes)) {
      selectionMessage.textContent = files.length > maximum
        ? `Choose no more than ${maximum} photos.`
        : 'One or more selected photos is empty or exceeds the per-file limit.';
      return;
    }
    const excludeBank = removeChoices.filter(choice => choice.checked).map(choice => Number(choice.value));
    const noun = count => count === 1 ? 'photo' : 'photos';
    selectionMessage.textContent = 'Checking for duplicate photos…';
    photoSelection = window.TailUploads.checkPhotoDuplicates(files, {
      url: photoEditor.dataset.photoDuplicatesUrl, excludeBank, csrf, signal,
    }).catch(() => ({files, skipped: 0, checkFailed: true}));
    photoSelection.then(async ({files: ready, skipped, checkFailed}) => {
      if (signal.aborted) return;
      const duplicateNotice = skipped ? `${skipped} duplicate ${noun(skipped)} skipped. ` : '';
      if (!ready.length) {
        selectionMessage.textContent = duplicateNotice + 'No new photos to upload.';
        return;
      }
      const size = formatBytes(ready.reduce((sum, file) => sum + file.size, 0));
      selectionMessage.textContent = duplicateNotice + `${ready.length} ${noun(ready.length)} ready to upload (${size}).`
        + (checkFailed ? ' Existing photos will be checked when you save.' : '');
      const match = await window.TailUploads.checkResume(ready).catch(() => null);
      if (signal.aborted || !match) return;
      selectionMessage.textContent = duplicateNotice + (match.confirmed === match.total
        ? 'These photos are already uploaded. Save to continue.'
        : `Unfinished upload found (${formatBytes(match.confirmed)} of ${formatBytes(match.total)} uploaded). Save to resume.`);
    });
  };
  const clearStagedUpload = () => {
    if (uploadToken) uploadToken.value = '';
    if (skippedInput) skippedInput.value = '0';
    if (stagedBox) stagedBox.hidden = true;
    const fieldErrors = $('[data-photo-field-errors]', photoEditor);
    if (fieldErrors && photoInput) {
      photoInput.removeAttribute('aria-invalid');
      const descriptions = (photoInput.getAttribute('aria-describedby') || '').split(/\s+/)
        .filter(id => id && id !== fieldErrors.id);
      if (descriptions.length) photoInput.setAttribute('aria-describedby', descriptions.join(' '));
      else photoInput.removeAttribute('aria-describedby');
    }
    fieldErrors?.remove();
    $$('[data-photo-field-error-summary]', photoEditor).forEach(item => item.remove());
    const summary = $('[data-animal-errors]', photoEditor);
    if (summary && !$('li', summary)) summary.hidden = true;
  };
  discardButton?.addEventListener('click', async () => {
    if (discardingPhotos || submittingPhotos) return;
    discardingPhotos = true;
    discardButton.disabled = true;
    discardStatus.hidden = true;
    const inputWasDisabled = photoInput?.disabled;
    if (photoInput) photoInput.disabled = true;
    try {
      if (uploadToken?.value) {
        await window.TailUploads.jsonRequest(`/uploads/${encodeURIComponent(uploadToken.value)}/discard`, {method:'POST', csrf});
      }
    } catch (error) {
      if (![404, 410].includes(error.status)) {
        discardStatus.textContent = error.status === 409 ? error.message : 'Could not discard the temporary photos. Please try again.';
        discardStatus.hidden = false;
        return;
      }
    } finally {
      discardingPhotos = false;
      discardButton.disabled = false;
      if (photoInput) photoInput.disabled = inputWasDisabled;
    }
    clearStagedUpload();
    if (photoInput) photoInput.value = '';
    updateSelectionMessage();
    if (selectionMessage) selectionMessage.textContent = 'No new photos selected.';
    photoInput?.focus();
  });
  photoInput?.addEventListener('change', () => {
    clearStagedUpload();
    updateSelectionMessage();
  });
  coverChoices.forEach((choice) => choice.addEventListener('change', () => {
    if (!choice.checked) return;
    const published = $(`[name="publish_photo"][value="${choice.value}"]`, photoEditor); if (published) published.checked = true; updatePublished();
    const removal = $(`[name="remove_photo"][value="${choice.value}"]`, photoEditor);
    if (removal?.checked) {
      removal.checked = false;
      updateSelectionMessage();
    }
  }));
  removeChoices.forEach((choice) => choice.addEventListener('change', () => {
    updateSelectionMessage();
    if (!choice.checked) return;
    const cover = $(`[name="primary_photo"][value="${choice.value}"]`, photoEditor);
    if (cover) cover.checked = false;
    const published = $(`[name="publish_photo"][value="${choice.value}"]`, photoEditor); if (published) published.checked = false; updatePublished();
  }));

  photoEditor.addEventListener('submit', async (event) => {
    if (submittingPhotos || discardingPhotos) {
      event.preventDefault();
      return;
    }
    if (!photoInput || photoInput.disabled || !photoInput.files.length) return;

    if (!window.crypto?.subtle) return; // The ordinary form uses server-side duplicate detection.
    event.preventDefault();
    submittingPhotos = true;
    const submitButtons = $$('button[type="submit"], button:not([type]), input[type="submit"]', photoEditor);
    const unlock = () => {
      submittingPhotos = false;
      submitButtons.forEach(button => { button.disabled = false; });
    };
    submitButtons.forEach(button => { button.disabled = true; });
    const checking = selectionController;
    const selected = photoSelection ? await photoSelection : {files: [...photoInput.files], skipped: 0};
    if (checking?.signal.aborted) {
      unlock();
      return;
    }
    const uploadStatus = $('[data-upload-status]', photoEditor);
    const progress = $('[data-upload-progress]', photoEditor);
    const message = $('[data-upload-message]', photoEditor);
    const uploadLabel = $('[data-upload-label]', photoEditor);
    const fileCount = selected.files.length;
    const fileNoun = fileCount === 1 ? 'photo' : 'photos';
    const formData = new FormData(photoEditor);
    formData.delete('photos');
    formData.set('photo_duplicates_skipped', selected.skipped);
    if (!fileCount) formData.delete('upload_token');
    uploadStatus.hidden = false;
    progress.value = 0;
    progress.hidden = !fileCount;
    uploadStatus.scrollIntoView({block: 'nearest', behavior: 'smooth'});

    if (fileCount) {
      const controller=new AbortController();
      const pause=document.createElement('button');pause.type='button';pause.className='button ghost compact';pause.textContent='Pause upload';
      pause.addEventListener('click',()=>controller.abort());uploadStatus.append(pause);
      uploadLabel.textContent = `Overall upload progress for ${fileCount} ${fileNoun}`;
      message.textContent = 'Preparing photos…';
      try{
        const transfer=await window.TailUploads.uploadFiles(selected.files,{csrf,signal:controller.signal,allowConsumedToken:$('[name="upload_token"]',photoEditor)?.value,onProgress:({confirmed,total,retry,processing,remainingSeconds})=>{
          progress.value=total?Math.floor(100*confirmed/total):0;
          const minutes=remainingSeconds!==null?Math.ceil(remainingSeconds/60):null;
          if (processing) {
            message.textContent = 'The photos have uploaded. We’re checking them before saving.';
          } else if (retry) {
            message.textContent = `The connection was interrupted. We’re retrying the upload (attempt ${retry} of 3) without restarting it.`;
          } else {
            const expiry = minutes === null ? '' : ` The temporary upload expires in about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}.`;
            message.textContent = `Overall upload: ${progress.value}% confirmed across ${fileCount} ${fileNoun}.${expiry}`;
          }
        }});
        formData.set('upload_token',transfer.token);
        const token=$('[name="upload_token"]',photoEditor);if(token) token.value=transfer.token;
      }catch(error){
        if (error.name === 'AbortError') {
          message.textContent = 'The upload is paused. Submit the form again to continue where you left off.';
        } else if (error.status && error.status < 500) {
          message.textContent = error.message;
        } else {
          message.textContent = `${error.message} Try again with the same photos to resume before the temporary upload expires.`;
        }
        unlock();pause.remove();return;
      }
      pause.remove();
    }
    const request = new XMLHttpRequest();

    uploadStatus.hidden = false;
    progress.value = 100;
    uploadLabel.textContent = fileCount ? `Overall upload progress for ${fileCount} ${fileNoun}` : 'Checking form';
    message.textContent = fileCount ? 'Images uploaded. Saving the form…' : 'Duplicate photos skipped. Checking for other changes…';

    request.open(photoEditor.method || 'POST', photoEditor.action || window.location.href);
    request.setRequestHeader('X-Photo-Form', '1');
    request.addEventListener('load', () => {
      const responseUrl = new URL(request.responseURL || window.location.href);
      if (responseUrl.pathname.endsWith('/login')) {
        message.textContent = 'Your sign-in session has ended. Sign in again in another tab, then return here. Your entries are still here.';
        unlock();
        return;
      }
      const isJson = request.getResponseHeader('Content-Type')?.includes('application/json');
      let payload;
      if (isJson) {
        try { payload = JSON.parse(request.responseText); } catch (_) { /* Use the error below. */ }
      }
      if (request.status === 409 && photoEditor.dataset.editLeaseUrl &&
          payload?.edit_lock_lost) {
        photoEditor.dispatchEvent(new Event('edit-lease-lost'));
        unlock();
        return;
      }
      if (request.status < 200 || request.status >= 400) {
        message.textContent = request.status === 403
          ? 'You no longer have permission to save this form. Check that you’re signed in to the right account before trying again.'
          : 'We couldn’t save the form. Your entries are still here. Please try again.';
        unlock();
        return;
      }
      if (isJson) {
        if (typeof payload?.redirect_url === 'string' && payload.redirect_url) {
          window.location.assign(payload.redirect_url);
        } else {
          message.textContent = 'We couldn’t confirm that your changes were saved. Your entries are still here. Please try again.';
          unlock();
        }
        return;
      }
      if (responseUrl.pathname !== window.location.pathname) {
        window.location.assign(responseUrl.href);
        return;
      }
      const parsed = new DOMParser().parseFromString(request.responseText, 'text/html');
      if (!parsed.querySelector('[data-photo-editor]')) {
        message.textContent = 'We couldn’t reopen the editor after saving. Your entries are still here. Please try again.';
        unlock();
        return;
      }
      document.title = parsed.title;
      $$('dialog[open]').forEach(dialog => dialog.close());
      document.body.replaceWith(parsed.body);
      window.TailEditLease?.initialize();
      initializePhotoEditors();
      initializeQuantityControls();
      window.scrollTo({top: 0, behavior: 'smooth'});
    });
    request.addEventListener('error', () => {
      message.textContent = 'The upload could not be completed. Check your connection and try again.';
      unlock();
    });
    request.send(formData);
  });
};

const initializePhotoEditors = () => { initializePasswordControls(); $$('[data-photo-editor]').forEach(initializePhotoEditor); };
initializePhotoEditors();

const createSelectionCropper = ({stage, image, selection, cropInput, ratio, maxWidth = 900, maxHeight = 680}) => {
  const loading = $('[data-crop-loading]', stage);
  const setLoading = (waiting) => {
    loading.hidden = !waiting;
    selection.inert = waiting;
  };
  let stageWidth = 0;
  let stageHeight = 0;
  let currentRatio = Number(ratio) || 1;
  let crop = {x: 0, y: 0, width: 0, height: 0};
  let ready = false;

  const savedCrop = () => {
    try { return JSON.parse(cropInput?.value || '{}'); } catch (_) { return {}; }
  };
  const minimumSize = () => {
    const maximumWidth = Math.min(stageWidth, stageHeight * currentRatio);
    const shortSide = Math.min(Math.min(stageWidth, stageHeight) * 0.12, maximumWidth / Math.max(1, currentRatio));
    return currentRatio >= 1
      ? {width: shortSide * currentRatio, height: shortSide}
      : {width: shortSide, height: shortSide / currentRatio};
  };
  const constrain = (candidate) => {
    const minimum = minimumSize();
    let width = Math.max(minimum.width, Math.min(stageWidth, candidate.width));
    let height = width / currentRatio;
    if (height > stageHeight) {
      height = stageHeight;
      width = height * currentRatio;
    }
    let x = Math.max(0, Math.min(stageWidth - width, candidate.x));
    let y = Math.max(0, Math.min(stageHeight - height, candidate.y));
    return {x, y, width, height};
  };
  const write = (notify = false, persist = true) => {
    if (!ready) return;
    crop = constrain(crop);
    Object.assign(selection.style, {
      left: `${crop.x}px`, top: `${crop.y}px`, width: `${crop.width}px`, height: `${crop.height}px`,
    });
    if (!persist) return;
    const value = JSON.stringify({
      x: crop.x / stageWidth,
      y: crop.y / stageHeight,
      width: crop.width / stageWidth,
      height: crop.height / stageHeight,
    });
    const changed = cropInput.value !== value;
    cropInput.value = value;
    if (notify && changed) cropInput.dispatchEvent(new Event('cropchange', {bubbles: true}));
  };
  const centered = (fill = 0.9) => {
    let width = stageWidth * fill;
    let height = width / currentRatio;
    if (height > stageHeight * fill) {
      height = stageHeight * fill;
      width = height * currentRatio;
    }
    crop = {x: (stageWidth - width) / 2, y: (stageHeight - height) / 2, width, height};
  };
  const fromNormalized = (value) => {
    const requested = {
      x: Number(value.x || 0) * stageWidth,
      y: Number(value.y || 0) * stageHeight,
      width: Number(value.width || 0) * stageWidth,
      height: Number(value.height || 0) * stageHeight,
    };
    if (!(requested.width > 0 && requested.height > 0)) {
      centered();
      return;
    }
    const centerX = requested.x + requested.width / 2;
    const centerY = requested.y + requested.height / 2;
    let width = requested.width;
    let height = width / currentRatio;
    if (height > requested.height) {
      height = requested.height;
      width = height * currentRatio;
    }
    crop = constrain({x: centerX - width / 2, y: centerY - height / 2, width, height});
  };
  const layout = (useStoredCrop = true) => {
    const shellWidth = stage.parentElement.clientWidth;
    if (!shellWidth || !image.naturalWidth || !image.naturalHeight) return false;
    const retained = savedCrop();
    const availableWidth = Math.min(maxWidth, shellWidth);
    const availableHeight = Math.min(maxHeight, Math.max(320, window.innerHeight * 0.68));
    const scale = Math.min(availableWidth / image.naturalWidth, availableHeight / image.naturalHeight);
    stageWidth = Math.max(1, image.naturalWidth * scale);
    stageHeight = Math.max(1, image.naturalHeight * scale);
    stage.style.width = `${stageWidth}px`;
    stage.style.height = `${stageHeight}px`;
    // Both dimensions and the crop coordinates use the same uniform scale.
    // A CSS width cap or flex shrink must never change just one dimension.
    stage.style.maxWidth = 'none';
    stage.style.flex = '0 0 auto';
    image.style.width = '100%';
    image.style.height = '100%';
    image.hidden = false;
    selection.hidden = false;
    ready = true;
    if (useStoredCrop) fromNormalized(retained);
    else centered();
    write(false, !useStoredCrop || !(retained.width > 0 && retained.height > 0));
    return true;
  };
  const setRatio = (nextRatio, reset = true) => {
    currentRatio = Number(nextRatio) || 1;
    if (!ready) return;
    if (reset) centered();
    else fromNormalized(savedCrop());
    write();
  };
  const stagePoint = (event) => {
    const bounds = stage.getBoundingClientRect();
    return {x: event.clientX - bounds.left, y: event.clientY - bounds.top};
  };
  const beginMove = (event) => {
    if (!ready || event.target.closest('[data-crop-handle]')) return;
    event.preventDefault();
    selection.setPointerCapture(event.pointerId);
    const start = stagePoint(event);
    const original = {...crop};
    const move = (nextEvent) => {
      const point = stagePoint(nextEvent);
      crop = constrain({...original, x: original.x + point.x - start.x, y: original.y + point.y - start.y});
      write(true);
    };
    const end = () => {
      selection.removeEventListener('pointermove', move);
      selection.removeEventListener('pointerup', end);
      selection.removeEventListener('pointercancel', end);
    };
    selection.addEventListener('pointermove', move);
    selection.addEventListener('pointerup', end);
    selection.addEventListener('pointercancel', end);
  };
  const beginResize = (event) => {
    if (!ready) return;
    event.preventDefault();
    event.stopPropagation();
    const handle = event.currentTarget;
    handle.setPointerCapture(event.pointerId);
    const corner = handle.dataset.cropHandle;
    const right = corner.includes('e');
    const bottom = corner.includes('s');
    const anchorX = right ? crop.x : crop.x + crop.width;
    const anchorY = bottom ? crop.y : crop.y + crop.height;
    const resize = (nextEvent) => {
      const point = stagePoint(nextEvent);
      const maximumWidth = right ? stageWidth - anchorX : anchorX;
      const maximumHeight = bottom ? stageHeight - anchorY : anchorY;
      const minimum = minimumSize();
      const requestedWidth = Math.max(Math.abs(point.x - anchorX), Math.abs(point.y - anchorY) * currentRatio);
      const width = Math.max(minimum.width, Math.min(requestedWidth, maximumWidth, maximumHeight * currentRatio));
      const height = Math.max(minimum.height, width / currentRatio);
      crop = constrain({
        x: right ? anchorX : anchorX - width,
        y: bottom ? anchorY : anchorY - height,
        width,
        height,
      });
      write(true);
    };
    const end = () => {
      handle.removeEventListener('pointermove', resize);
      handle.removeEventListener('pointerup', end);
      handle.removeEventListener('pointercancel', end);
    };
    handle.addEventListener('pointermove', resize);
    handle.addEventListener('pointerup', end);
    handle.addEventListener('pointercancel', end);
  };
  const resizeFromCenter = (factor) => {
    const centerX = crop.x + crop.width / 2;
    const centerY = crop.y + crop.height / 2;
    const width = crop.width * factor;
    crop = constrain({x: centerX - width / 2, y: centerY - width / currentRatio / 2, width, height: width / currentRatio});
    write(true);
  };

  selection.addEventListener('pointerdown', beginMove);
  $$('[data-crop-handle]', selection).forEach((handle) => handle.addEventListener('pointerdown', beginResize));
  selection.addEventListener('keydown', (event) => {
    const amount = event.shiftKey ? 20 : 5;
    if (event.key === 'ArrowLeft') crop.x -= amount;
    else if (event.key === 'ArrowRight') crop.x += amount;
    else if (event.key === 'ArrowUp') crop.y -= amount;
    else if (event.key === 'ArrowDown') crop.y += amount;
    else if (event.key === '+' || event.key === '=') return event.preventDefault(), resizeFromCenter(1.05);
    else if (event.key === '-' || event.key === '_') return event.preventDefault(), resizeFromCenter(0.95);
    else return;
    event.preventDefault();
    write(true);
  });
  window.addEventListener('resize', () => layout(true));
  if (typeof ResizeObserver === 'function') {
    const shell = stage.parentElement;
    let lastWidth = shell.clientWidth;
    new ResizeObserver(() => {
      const width = shell.clientWidth;
      if (width === lastWidth) return;
      lastWidth = width;
      // A photo can finish loading while its card is hidden on another step.
      if (width) layout(true);
    }).observe(shell);
  }
  return {layout, setRatio, setLoading};
};

const brandingForm = $('[data-branding-form]');
if (brandingForm) {
  const csrfToken = $('[name="csrfmiddlewaretoken"]', brandingForm)?.value;
  const previewTemplate = brandingForm.dataset.previewUrlTemplate;
  const editHeaders = () => ({
    'X-CSRFToken': csrfToken,
    'X-Edit-Lease': $('[name="edit_lease_token"]', brandingForm)?.value || '',
  });
  let imageSession = null;
  let startingSession = null;
  let previewCount = 0;
  let saving = false;
  let restoreAfterNavigation;
  const failedPreviews = new Set();
  const sessionStatus = $('[data-branding-session-status]', brandingForm);
  const errorBox = $('[data-branding-errors]', brandingForm);
  const saveStatus = $('[data-branding-save-status]', brandingForm);
  const saveMessage = $('[data-branding-save-message]', brandingForm);
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted || !restoreAfterNavigation) return;
    restoreAfterNavigation();
    restoreAfterNavigation = null;
    saveStatus.hidden = true;
  });
  const startImageSession = () => {
    if (imageSession) return Promise.resolve();
    if (!startingSession) {
      startingSession = (async () => {
        const data = new FormData(); data.append('action', 'start');
        const response = await fetch(previewTemplate.replace('ASSET_KIND', 'logo'), {method:'POST', headers:editHeaders(), body:data});
        if (!response.ok) throw new Error('Could not start image editing session.');
        const result = await response.json();
        imageSession = performance.now() + result.remaining_seconds * 1000;
        $('[data-branding-session]', brandingForm).hidden = false;
        const tick = () => {
          const seconds = Math.max(0, Math.ceil((imageSession - performance.now()) / 1000));
          const timer = $('[data-branding-countdown]', brandingForm);
          const label = seconds ? `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}` : 'Expired';
          if (timer.textContent !== label) timer.textContent = label;
          if (seconds) setTimeout(tick, 250);
          else sessionStatus.textContent = 'Image editing expired. Discard changes and select your images again.';
        }; tick();
      })().finally(() => { startingSession = null; });
    }
    return startingSession;
  };
  $('[data-branding-cancel]', brandingForm)?.addEventListener('click', async (event) => {
    event.target.disabled = true;
    try {
      const data = new FormData(); data.append('action', 'discard');
      const response = await fetch(previewTemplate.replace('ASSET_KIND', 'logo'), {method:'POST', headers:editHeaders(), body:data});
      if (!response.ok) throw new Error('Changes could not be canceled. Try again.');
      window.location.assign(brandingForm.dataset.cancelUrl);
    } catch (error) { showSaveErrors({__all__:[{message:error.message}]}); event.target.disabled = false; }
  });
  const discardButton = $('[data-branding-discard]', brandingForm);
  discardButton?.addEventListener('click', async () => {
    discardButton.disabled = true;
    try {
      const data = new FormData(); data.append('action', 'discard');
      data.append('preserve_fields', '1');
      ['name', 'primary_color', 'secondary_color'].forEach((name) => {
        const field = $(`[name="${name}"]`, brandingForm); if (field) data.append(name, field.value);
      });
      const response = await fetch(previewTemplate.replace('ASSET_KIND', 'logo'), {method:'POST', headers:editHeaders(), body:data});
      if (!response.ok) throw new Error('Image changes could not be discarded. Try again.');
      const result = await response.json();
      window.location.assign(result.redirect_url);
    } catch (error) {
      sessionStatus.textContent = error.message;
      discardButton.disabled = false;
    }
  });
  const showSaveErrors = (errors, labels = {}) => {
    const heading = document.createElement('strong'); heading.textContent = 'Settings were not saved. Please correct the following:';
    const list = document.createElement('ul');
    for (const [name, items] of Object.entries(errors)) {
      for (const error of items) {
        const item = document.createElement('li');
        item.textContent = (name === '__all__' ? '' : `${labels[name] || name}: `) + error.message;
        list.append(item);
      }
    }
    errorBox.replaceChildren(heading, list); errorBox.hidden = false;
    errorBox.focus();
  };
  brandingForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (saving) return;
    if (previewCount || startingSession || failedPreviews.size || (imageSession && performance.now() >= imageSession)) {
      const message = previewCount || startingSession ? 'Wait for image previews to finish.' : failedPreviews.size ? 'Fix the image preview error or discard your image changes before saving.' : 'Image editing expired. Discard changes and select your images again.';
      showSaveErrors({__all__:[{message}]});
      return;
    }
    // Capture enabled metadata, then omit files already held privately by the server.
    const data = new FormData(brandingForm);
    const pendingKinds = ['logo', 'banner', 'favicon'].filter((kind) => $(`[name="${kind}_pending_token"]`, brandingForm)?.value);
    pendingKinds.forEach((kind) => data.delete(`${kind}_upload`));
    const hasFiles = ['logo', 'banner', 'favicon'].some((kind) => $(`[name="${kind}_upload"]`, brandingForm)?.files.length && !pendingKinds.includes(kind));
    if (hasFiles) {
      showSaveErrors({__all__:[{message:'Select the image again and wait for its crop preview before saving.'}]});
      return;
    }
    const controls = $$('input,select,textarea,button', brandingForm).map((control) => [control, control.disabled]);
    const restore = () => {
      saving = false;
      delete saveStatus.dataset.savePending;
      controls.forEach(([control, disabled]) => { control.disabled = disabled; });
    };
    saving = true; controls.forEach(([control]) => { control.disabled = true; });
    errorBox.hidden = true;
    saveStatus.hidden = false;
    saveStatus.dataset.savePending = '';
    saveMessage.textContent = pendingKinds.length || imageSession ? 'Applying image crops and saving settings…' : 'Saving settings…';
    saveStatus.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    const request = new XMLHttpRequest(); request.open('POST', brandingForm.action || location.href);
    request.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
    request.setRequestHeader('Accept', 'application/json');
    request.onload = () => {
      try {
        const result = JSON.parse(request.responseText);
        if (request.status >= 200 && request.status < 300 && result.redirect_url) {
          saveMessage.textContent = 'Settings saved. Opening the saved settings…';
          restoreAfterNavigation = restore;
          window.location.assign(result.redirect_url);
          return;
        }
        if (result.edit_lock_lost) {
          brandingForm.dispatchEvent(new Event('edit-lease-lost'));
          saveMessage.textContent = result.error;
          restore();
          return;
        }
        if (result.errors) {
          showSaveErrors(result.errors, result.field_labels);
          saveMessage.textContent = 'Correct the errors above, then save again.';
          restore();
          return;
        }
        throw new Error('Unexpected save response.');
      } catch (_) {
        showSaveErrors({__all__:[{message:'Settings could not be saved. Reload the page and try again.'}]});
        saveMessage.textContent = 'Save failed.'; restore();
      }
    };
    request.onerror = request.onabort = () => {
      showSaveErrors({__all__:[{message:'Save failed. Check your connection and try again.'}]});
      saveMessage.textContent = 'Save failed.'; restore();
    };
    try { request.send(data); } catch (_) { request.onerror(); }
  });

  $$('[data-live-name]', brandingForm).forEach((node) => {
    $('[name="name"]', brandingForm)?.addEventListener('input', (event) => { node.textContent = event.target.value; });
  });
  $$('[data-color-picker]', brandingForm).forEach((picker) => {
    const textInput = document.getElementById(picker.dataset.colorTarget);
    const variable = textInput?.name === 'primary_color' ? '--primary' : '--secondary';
    const apply = (value) => {
      if (!/^#[0-9a-f]{6}$/i.test(value)) return;
      picker.value = value;
      document.documentElement.style.setProperty(variable, value);
    };
    if (textInput) apply(textInput.value);
    picker.addEventListener('input', () => { if (textInput) textInput.value = picker.value.toUpperCase(); apply(picker.value); });
    textInput?.addEventListener('input', () => apply(textInput.value));
  });

  $$('[data-branding-cropper]', brandingForm).forEach((cropper) => {
    const kind = cropper.dataset.kind;
    const stage = $('[data-crop-stage]', cropper);
    const image = $('[data-crop-image]', cropper);
    const selection = $('[data-crop-selection]', cropper);
    const placeholder = $('[data-crop-placeholder]', cropper);
    const status = $('[data-crop-status]', cropper);
    const fileInput = $(`[name="${kind}_upload"]`, cropper);
    const cropInput = $(`[name="${kind}_crop"]`, cropper);
    const pendingInput = $(`[name="${kind}_pending_token"]`, cropper);
    const removeInput = $(`[name="${kind}_remove"]`, cropper);
    const banner = kind === 'banner' ? $('[data-live-banner]', brandingForm) : null;
    const bannerCrop = banner?.querySelector('[data-live-banner-crop]');
    const bannerSource = banner?.querySelector('img');
    const ratio = Number(cropper.dataset.ratio || 1);
    const renderBannerCrop = () => {
      if (!bannerCrop) return;
      banner.hidden = Boolean(removeInput?.checked);
      if (banner.hidden || !image.naturalWidth || !image.naturalHeight) {
        if (!bannerSource.getAttribute('src') && bannerCrop.hidden) banner.hidden = true;
        return;
      }
      const crop = JSON.parse(cropInput.value || '{}');
      if (!(crop.width > 0 && crop.height > 0)) return;
      const context = bannerCrop.getContext('2d', {alpha:false});
      if (!context) return;
      bannerCrop.width = 720;
      bannerCrop.height = Math.max(1, Math.round(720 / ratio));
      context.drawImage(image, crop.x * image.naturalWidth, crop.y * image.naturalHeight,
        crop.width * image.naturalWidth, crop.height * image.naturalHeight,
        0, 0, bannerCrop.width, bannerCrop.height);
      bannerSource.hidden = true;
      bannerCrop.hidden = false;
    };
    let previewVersion = 0;
    let previewRequest = null;
    let previewController = null;
    let cancelPreviewLoad = null;
    const controller = createSelectionCropper({
      stage,
      image,
      selection,
      cropInput,
      ratio,
      maxWidth: kind === 'banner' ? 900 : 430,
      maxHeight: kind === 'banner' ? 520 : 520,
    });
    const imageReady = (useStoredCrop = false) => {
      if (!controller.layout(useStoredCrop)) return;
      placeholder.hidden = true;
      if (!useStoredCrop) renderBannerCrop();
    };
    const storedPreviewUnavailable = () => {
      image.hidden = true;
      selection.hidden = true;
      placeholder.textContent = 'Saved image preview unavailable. Choose an image to replace it.';
      placeholder.hidden = false;
    };
    if (image.src) {
      const instructions = status.textContent;
      const storedPreviewFinished = (loaded) => {
        if (previewVersion) return;
        if (loaded) {
          imageReady(true);
          status.textContent = instructions;
        } else {
          storedPreviewUnavailable();
          status.textContent = placeholder.textContent;
        }
        controller.setLoading(false);
      };
      if (image.complete) {
        storedPreviewFinished(Boolean(image.naturalWidth));
      } else {
        controller.setLoading(true);
        status.textContent = 'Loading crop preview…';
        image.addEventListener('load', () => storedPreviewFinished(true), {once: true});
        image.addEventListener('error', () => storedPreviewFinished(false), {once: true});
      }
    }
    const cropUpdated = () => {
      renderBannerCrop();
      startImageSession().catch((error) => { status.textContent = error.message; });
    };
    removeInput?.addEventListener('change', cropUpdated);
    cropInput.addEventListener('cropchange', cropUpdated);

    fileInput?.addEventListener('change', async () => {
      const file = fileInput.files?.[0];
      if (!file) { failedPreviews.delete(kind); return; }
      const version = ++previewVersion;
      previewController?.abort();previewController=new AbortController();
      previewRequest?.abort();
      cancelPreviewLoad?.();
      pendingInput.value = '';
      controller.setLoading(true);
      status.textContent = 'Preparing crop preview…';
      previewCount += 1;
      const formData = new FormData();
      try {
        await startImageSession();
        if (version !== previewVersion) return;
        const transfer=await window.TailUploads.uploadFiles([file],{purpose:kind,scope:'branding',csrf:csrfToken,signal:previewController.signal,discardOnAbort:true,onProgress:({confirmed,total,retry,processing})=>{
          if(version===previewVersion)status.textContent=processing?'Upload complete. Checking image…':retry?`Retrying image upload (${retry}/3)…`:`Uploading image: ${Math.floor(100*confirmed/total)}% confirmed`;
        }});
        if(version!==previewVersion)return;
        formData.set('upload_token',transfer.token);
        status.textContent='Upload complete. Preparing preview…';
        const result = await new Promise((resolve, reject) => {
          const request = new XMLHttpRequest(); previewRequest = request;
          request.open('POST', previewTemplate.replace('ASSET_KIND', kind));
          Object.entries(editHeaders()).forEach(([key, value]) => request.setRequestHeader(key, value));
          request.onload = () => {
            try {
              const data = JSON.parse(request.responseText);
              if (request.status < 200 || request.status >= 300 || !data.pending_token || !data.preview_url) throw new Error(data.error || 'The image preview could not be generated.');
              resolve(data);
            } catch (error) { reject(error); }
          };
          request.onerror = () => reject(new Error('Upload failed. Check your connection and try again.'));
          request.onabort = () => reject(new Error('Image selection changed.'));
          request.send(formData);
        });
        if (version !== previewVersion) return;
        previewRequest = null;
        await new Promise((resolve, reject) => {
          const finish = () => { image.onload = null; image.onerror = null; cancelPreviewLoad = null; };
          cancelPreviewLoad = () => { finish(); resolve(); };
          image.onload = () => {
            finish();
            if (version !== previewVersion) { resolve(); return; }
            imageReady(false);
            pendingInput.value = result.pending_token;
            status.textContent = `Uploaded ${file.name}. Move or resize the selection to choose the area to show.`;
            if (kind === 'logo') {
              const logo = $('[data-live-logo]', brandingForm); if (logo) { logo.src = result.preview_url; logo.hidden = false; }
              const fallback = $('[data-live-logo-fallback]', brandingForm); if (fallback) fallback.hidden = true;
            }
            if (kind === 'favicon') $('[data-live-favicon]', brandingForm)?.setAttribute('src', result.preview_url);
            resolve();
          };
          image.onerror = () => { finish(); reject(new Error('The uploaded preview could not be loaded. Select the image again.')); };
          image.src = result.preview_url;
        });
        if (version === previewVersion) failedPreviews.delete(kind);
      } catch (error) {
        if (version === previewVersion) { status.textContent = error.message; failedPreviews.add(kind); }
      } finally {
        if (version === previewVersion) controller.setLoading(false);
        previewCount -= 1;
      }
    });
  });
}

const photoCropForm = $('[data-photo-crop-form]');
if (photoCropForm) {
  const landscapeRatio = Number(photoCropForm.dataset.landscapeRatio || 4 / 3);
  const finalizeButtons = $$('[data-finalize-crops]', photoCropForm);
  const cropEditing = $('[data-crop-editing]', photoCropForm);
  const saveStatus = $('[data-crop-save-status]', photoCropForm);
  const saveMessage = $('[data-crop-save-message]', photoCropForm);
  const cancelForm = $('.cancel-batch-form');
  const cancelButton = $('button[type=submit]', cancelForm);
  const croppers = $$('[data-photo-cropper]', photoCropForm);
  let previewsRemaining = croppers.length;
  let previewFailed = false;
  let expired = false;
  let saving = false;
  let canceling = false;
  const syncSaveAvailability = () => {
    const waiting = previewsRemaining > 0 && !previewFailed && !expired;
    const unavailable = !croppers.length || waiting || previewFailed || expired;
    finalizeButtons.forEach(button => { button.disabled = unavailable; });
    if (!saving) saveMessage.textContent = waiting ? 'Loading crop previews…' : '';
  };

  syncSaveAvailability();
  photoCropForm.addEventListener('submit', (event) => {
    if (saving || canceling || finalizeButtons.every(button => button.disabled)) {
      event.preventDefault();
      return;
    }
    saving = true;
    cropEditing.inert = true;
    cancelButton.disabled = true;
    // Keep the clicked button successful so the POST retains its destination.
    finalizeButtons.forEach(button => button.setAttribute('aria-disabled', 'true'));
    saveStatus.dataset.savePending = '';
    saveMessage.textContent = 'Saving photo crops…';
  });
  cancelForm.addEventListener('submit', (event) => {
    if (saving || canceling) {
      event.preventDefault();
      return;
    }
    canceling = true;
    cancelButton.disabled = true;
  });
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted || (!saving && !canceling)) return;
    saving = false;
    canceling = false;
    cropEditing.inert = false;
    cancelButton.disabled = false;
    finalizeButtons.forEach(button => button.removeAttribute('aria-disabled'));
    delete saveStatus.dataset.savePending;
    saveMessage.textContent = '';
  });

  croppers.forEach((cropper) => {
    const stage = $('[data-photo-crop-stage]', cropper);
    const image = $('[data-photo-crop-image]', cropper);
    const selection = $('[data-photo-crop-selection]', cropper);
    const cropValue = $('[data-photo-crop-value]', cropper);
    const orientation = $('[data-photo-orientation]', cropper);
    const controller = createSelectionCropper({stage, image, selection, cropInput: cropValue, ratio: landscapeRatio});
    const applyOrientation = () => {
      const ratio = orientation.value === 'portrait' ? 1 / landscapeRatio : landscapeRatio;
      controller.setRatio(ratio, true);
    };
    const imageLoaded = () => {
      const defaultOrientation = image.naturalHeight > image.naturalWidth ? 'portrait' : 'landscape';
      orientation.value = orientation.dataset.savedOrientation || defaultOrientation;
      controller.setRatio(orientation.value === 'portrait' ? 1 / landscapeRatio : landscapeRatio, true);
      controller.layout();
      controller.setLoading(false);
      previewsRemaining -= 1;
      syncSaveAvailability();
    };
    const imageUnavailable = () => {
      controller.setLoading(false);
      image.hidden = true;
      stage.parentElement.hidden = true;
      orientation.disabled = true;
      $('[data-photo-crop-error]', cropper).hidden = false;
      previewFailed = true;
      syncSaveAvailability();
    };
    if (image.complete) {
      if (image.naturalWidth) imageLoaded();
      else imageUnavailable();
    } else {
      controller.setLoading(true);
      image.addEventListener('load', imageLoaded, {once: true});
      image.addEventListener('error', imageUnavailable, {once: true});
    }
    orientation.addEventListener('change', applyOrientation);
  });

  const countdown = $('[data-batch-countdown]');
  const timeNode = $('[data-countdown-time]', countdown);
  const statusNode = $('[data-countdown-status]', countdown);
  const initialRemaining = Math.max(0, new Date(countdown.dataset.expiresAt) - new Date(countdown.dataset.serverNow));
  const started = performance.now();
  let announced = new Set();
  const updateCountdown = () => {
    const remaining = Math.max(0, initialRemaining - (performance.now() - started));
    const totalSeconds = Math.ceil(remaining / 1000);
    const minutes = Math.floor(totalSeconds / 60), seconds = totalSeconds % 60;
    timeNode.textContent = `${minutes}:${String(seconds).padStart(2, '0')}`;
    for (const threshold of [600, 300, 60]) {
      if (totalSeconds <= threshold && !announced.has(threshold)) {
        announced.add(threshold); statusNode.textContent = `${Math.ceil(threshold / 60)} minute${threshold === 60 ? '' : 's'} remaining.`;
      }
    }
    if (remaining <= 0) {
      expired = true;
      statusNode.textContent = 'This crop session has expired.';
      syncSaveAvailability();
      $$('[data-crop-loading]', photoCropForm).forEach((loading) => { loading.hidden = true; });
      $$('input,select', photoCropForm).forEach((control) => { control.disabled = true; });
      return;
    }
    window.setTimeout(updateCountdown, 250);
  };
  updateCountdown();
}

const systemRefreshForm = $('[data-system-refresh-form]');
if (systemRefreshForm) {
  const select = $('[data-system-refresh]', systemRefreshForm);
  const status = $('[data-system-refresh-status]', systemRefreshForm);
  const snapshot = $('[data-system-snapshot]');
  let source;

  // Keep matching cards and values in the DOM so refreshes do not detach the viewport anchor.
  const patchSnapshotChildren = (current, next) => {
    const previous = [...current.childNodes];
    [...next.childNodes].forEach((child, index) => {
      const existing = previous[index];
      if (!existing) current.append(child.cloneNode(true));
      else if (existing.nodeType !== child.nodeType || existing.nodeName !== child.nodeName) {
        existing.replaceWith(child.cloneNode(true));
      } else if (existing.nodeType === 1) {
        for (const {name} of [...existing.attributes]) {
          if (!child.hasAttribute(name)) existing.removeAttribute(name);
        }
        for (const {name, value} of child.attributes) {
          if (existing.getAttribute(name) !== value) existing.setAttribute(name, value);
        }
        patchSnapshotChildren(existing, child);
      } else if (existing.nodeValue !== child.nodeValue) {
        existing.nodeValue = child.nodeValue;
      }
    });
    previous.slice(next.childNodes.length).forEach(child => child.remove());
  };

  const updateSnapshot = (html, message) => {
    if (!snapshot) return true;
    const incoming = document.createElement('template');
    incoming.innerHTML = html;
    if (!incoming.content.children.length) return false;
    const top = window.scrollY;
    patchSnapshotChildren(snapshot, incoming.content);
    if (status) status.textContent = message;
    const scroller = document.scrollingElement;
    const target = Math.min(top, Math.max(0, scroller.scrollHeight - scroller.clientHeight));
    if (window.scrollY !== target) window.scrollTo({top: target, behavior: 'instant'});
    return true;
  };

  const closeSystemStream = () => {
    source?.close();
    source = null;
  };
  const startSystemStream = () => {
    closeSystemStream();
    if (document.hidden) return;
    if (status) status.hidden = false;
    if (typeof EventSource !== 'function') {
      if (status) status.textContent = 'Live updates are unavailable in this browser. Reload the page to see a new snapshot.';
      return;
    }
    const seconds = Number(select?.value || 5);
    const streamUrl = new URL(systemRefreshForm.dataset.systemStreamUrl, window.location.href);
    streamUrl.searchParams.set('refresh', String(seconds));
    if (status) status.textContent = 'Connecting for live updates…';
    const stream = new EventSource(streamUrl);
    source = stream;
    stream.addEventListener('snapshot', (event) => {
      if (source !== stream) return;
      let payload;
      try { payload = JSON.parse(event.data); } catch (_) { /* Keep the last good snapshot. */ }
      const time = new Intl.DateTimeFormat([], {hour: 'numeric', minute: '2-digit', second: '2-digit'}).format(new Date());
      const message = `Live every ${seconds} second${seconds === 1 ? '' : 's'} · updated ${time}`;
      if (typeof payload?.html !== 'string' || !updateSnapshot(payload.html, message)) {
        if (status) status.textContent = 'We couldn’t read the latest update. The last available snapshot is still shown.';
        return;
      }
    });
    stream.addEventListener('error', () => {
      if (source !== stream || !status) return;
      status.textContent = stream.readyState === EventSource.CLOSED
        ? 'Live updates stopped. Reload the page to reconnect.'
        : 'Live updates were interrupted. We’re trying to reconnect.';
    });
  };

  select?.addEventListener('change', () => {
    const url = new URL(window.location.href);
    url.searchParams.set('refresh', select.value);
    window.history.replaceState({}, '', url);
    startSystemStream();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      closeSystemStream();
      if (status) status.textContent = 'Live updates paused while this tab is hidden.';
    } else {
      startSystemStream();
    }
  });
  window.addEventListener('beforeunload', closeSystemStream);
  startSystemStream();
}

// Search suggestions for filter forms.
const searchPickerCleanup = new WeakMap();
const initializeSearchPickers = (root = document) => $$('[data-search-picker]', root).forEach((picker) => {
  const input = $('[data-search-picker-query]', picker);
  const selected = $('[data-search-picker-id]', picker);
  const popup = $('[data-search-picker-results]', picker);
  const options = $('[data-search-picker-options]', picker);
  const count = $('[data-search-picker-count]', picker);
  const message = $('[data-search-picker-message]', picker);
  const previous = $('[data-search-picker-previous]', picker);
  const next = $('[data-search-picker-next]', picker);
  const form = input.form;
  let controller = null, timer = null, revision = 0, page = 1, active = -1, buttons = [];
  input.setAttribute('role', 'combobox');
  input.setAttribute('aria-autocomplete', 'list');
  input.setAttribute('aria-haspopup', 'listbox');
  input.setAttribute('aria-controls', options.id);
  input.setAttribute('aria-expanded', 'false');
  const setActive = (index) => {
    active = index;
    buttons.forEach((button, i) => button.classList.toggle('is-active', i === active));
    if (buttons[active]) {
      input.setAttribute('aria-activedescendant', buttons[active].id);
      buttons[active].scrollIntoView({block:'nearest'});
    } else input.removeAttribute('aria-activedescendant');
  };
  const cancel = () => { clearTimeout(timer); controller?.abort(); revision += 1; };
  const close = () => {
    cancel(); popup.hidden = true; input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-busy'); setActive(-1);
  };
  const positionPopup = () => {
    if (popup.hidden || !form) return;
    const field = picker.getBoundingClientRect();
    const left = form.getBoundingClientRect().left + form.clientLeft;
    const available = form.clientWidth;
    const width = Math.min(Math.max(320, field.width), available);
    const start = Math.max(left, Math.min(field.left, left + available - width));
    popup.style.setProperty('--picker-width', `${width}px`);
    popup.style.setProperty('--picker-offset', `${start - field.left}px`);
  };
  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(positionPopup) : null;
  observer?.observe(picker);
  if (form) observer?.observe(form);
  window.addEventListener('resize', positionPopup);
  const open = () => {
    popup.hidden = false;
    positionPopup();
    input.setAttribute('aria-expanded', 'true');
  };
  const choose = (animal) => {
    if (selected) selected.value = animal?.id || '';
    input.value = animal?.value ?? animal?.label ?? '';
    input.focus({preventScroll:true}); close();
  };
  const renderOption = (animal) => {
    const button = document.createElement('button');
    button.type = 'button'; button.tabIndex = -1; button.className = 'search-picker-option';
    button.id = `${options.id}-${buttons.length}`;
    button.setAttribute('role', 'option');
    button.setAttribute('aria-selected', String(selected ? selected.value === (animal?.id || '') : input.value === animal.value));
    const name = document.createElement('span'); name.textContent = animal?.name || 'All animals';
    button.append(name);
    const description = animal?.description ?? animal?.animal_id;
    if (description) {
      const detail = document.createElement('small');
      detail.textContent = description;
      button.append(detail);
    }
    button.addEventListener('pointerdown', (event) => event.preventDefault());
    button.addEventListener('click', () => choose(animal));
    buttons.push(button); options.append(button);
  };
  const load = async (requestedPage = 1) => {
    cancel(); const current = revision; controller = new AbortController();
    open(); input.setAttribute('aria-busy', 'true');
    options.replaceChildren(); buttons = []; setActive(-1);
    count.textContent = '…'; message.textContent = 'Loading suggestions…'; previous.disabled = next.disabled = true;
    const url = new URL(picker.dataset.searchUrl, window.location.href);
    for (const name of (picker.dataset.filterFields || '').split(' ').filter(Boolean)) {
      const field = input.form.elements.namedItem(name);
      if (field && (field.type !== 'checkbox' || field.checked)) url.searchParams.set(name, field.value);
    }
    url.searchParams.set('q', selected?.value ? '' : input.value.trim());
    url.searchParams.set('page', requestedPage);
    try {
      const response = await fetch(url, {signal:controller.signal, headers:{'Accept':'application/json'}});
      if (!response.ok) throw new Error('Animal search failed.');
      const data = await response.json();
      if (current !== revision) return;
      page = data.page;
      if (selected) renderOption(null);
      data.results.forEach(renderOption);
      count.textContent = data.count ? `${data.start}–${data.end} of ${data.count}` : '0 matches';
      if (selected) {
        message.textContent = data.count ? 'Choose an animal, or choose All animals to clear the selection.' : 'No animals with submissions match your search. Try another name or ID.';
      } else {
        message.textContent = data.count ? '' : 'No suggestions match your search. Try a different name or search term.';
      }
      previous.disabled = !data.has_previous; next.disabled = !data.has_next;
    } catch (error) {
      if (current === revision && error.name !== 'AbortError') {
        count.textContent = ''; message.textContent = 'We couldn’t load suggestions. You can still search with what you typed.';
      }
    } finally { if (current === revision) input.removeAttribute('aria-busy'); }
  };
  input.addEventListener('focus', () => load());
  input.addEventListener('input', () => {
    if (selected) selected.value = '';
    cancel(); options.replaceChildren(); buttons = []; setActive(-1);
    open(); message.textContent = 'Searching…'; count.textContent = ''; previous.disabled = next.disabled = true;
    timer = setTimeout(() => load(), 250);
  });
  input.addEventListener('keydown', async (event) => {
    if (event.key === 'Escape' && !popup.hidden) { event.preventDefault(); close(); }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); if (popup.hidden) await load();
      if (buttons.length) setActive(active < 0 ? (event.key === 'ArrowDown' ? 0 : buttons.length - 1) : (active + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length);
    }
    if (event.key === 'Enter' && !popup.hidden && active >= 0) { event.preventDefault(); buttons[active].click(); }
  });
  previous.addEventListener('click', () => load(page - 1));
  next.addEventListener('click', () => load(page + 1));
  const closeOutside = event => { if (!picker.contains(event.target)) close(); };
  document.addEventListener('pointerdown', closeOutside);
  document.addEventListener('focusin', closeOutside);
  searchPickerCleanup.set(picker, () => {
    cancel();
    observer?.disconnect();
    window.removeEventListener('resize', positionPopup);
    document.removeEventListener('pointerdown', closeOutside);
    document.removeEventListener('focusin', closeOutside);
  });
});
initializeSearchPickers();

// Live age and measurement controls.
const measurementMath = {
  fraction(text) {
    if (!/^(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)$/.test(text)) return null;
    const [whole, decimals = ''] = text.split('.');
    return {n:BigInt((whole || '0') + decimals), d:10n ** BigInt(decimals.length)};
  },
  multiply: (value, n, d = 1n) => ({n:value.n * n, d:value.d * d}),
  sum: (left, right) => ({n:left.n * right.d + right.n * left.d, d:left.d * right.d}),
  fixed(value, places) {
    const scale = 10n ** BigInt(places);
    const rounded = (value.n * scale * 2n + value.d) / (2n * value.d);
    const digits = String(rounded).padStart(places + 1, '0');
    return places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits;
  },
  weightParts(kg) {
    const total = this.multiply(kg, 1000000000000n, 28349523125n);
    let pounds = total.n / (total.d * 16n);
    const remainder = {n:total.n - pounds * 16n * total.d, d:total.d};
    let ounces = this.fixed(remainder, 1);
    if (Number(ounces) >= 16) { pounds += 1n; ounces = '0.0'; }
    return [String(pounds), ounces];
  },
};
const initializeQuantityControls = (context = document) => {
initializeUnsignedNumbers(context);
$$('[data-age-control]', context).forEach((group) => {
  if (group.dataset.ageInitialized) return; group.dataset.ageInitialized = 'true';
  const age = $('[name="age"]', group), units = $('[name="age_unit"]', group), help = $('[data-age-help]', group);
  help.setAttribute('aria-live', 'polite');
  const sync = (changed = false) => {
    const weeks = units.value === 'Weeks';
    age.dataset.nonnegativeDecimal = weeks ? '0' : '1';
    age.setAttribute('inputmode', weeks ? 'numeric' : 'decimal');
    age.setAttribute('pattern', weeks ? '[0-9]+' : '[0-9]+(?:[.][0-9]{1,1})?');
    let reset = false;
    if (weeks && age.value && Number.isFinite(Number(age.value))) {
      if (Number.isInteger(Number(age.value))) age.value = String(Number(age.value));
      else if (changed) { age.value = ''; reset = true; }
    }
    age.setCustomValidity(weeks && age.value && !Number.isInteger(Number(age.value)) ? 'Enter a whole number of weeks.' : '');
    help.textContent = reset ? 'Weeks use whole numbers. Please enter the age again.' : weeks ? 'Enter whole weeks.' : 'Months and years allow one decimal place.';
    age.dispatchEvent(new Event('unsignedprecisionchange'));
  };
  units.addEventListener('change', () => sync(true));
  age.addEventListener('input', () => age.setCustomValidity(units.value === 'Weeks' && age.value && !Number.isInteger(Number(age.value)) ? 'Enter a whole number of weeks.' : ''));
  sync();
});
const measurementGroups = $$('[data-measurement]', context);
const measurementToggle = $$('[data-measurements-unit]', context)[0];
if (!measurementToggle || measurementToggle.dataset.measurementsInitialized) return;
measurementToggle.dataset.measurementsInitialized = 'true';
let displayedMeasurementUnits = measurementToggle?.value || 'imperial';
measurementGroups.forEach((group) => {
  const kind = group.dataset.measurement;
  const metric = $(`[name="${kind}"]`, group), source = $(`[name="${kind}_source"]`, group);
  const pounds = $('[name="weight_lb"]', group), ounces = $('[name="weight_oz"]', group), inches = $('[name="height_in"]', group);
  const help = $('[data-measurement-help]', group), equivalent = $('[data-measurement-equivalent]', group);
  const metricPanel = $('[data-metric-inputs]', group), imperialPanel = $('[data-imperial-inputs]', group);
  const inputs = kind === 'weight' ? [metric, pounds, ounces] : [metric, inches];
  inputs.forEach((field) => { field.disabled = false; });
  const value = (field) => field.value.trim() === '' ? null : Number(field.value);
  const resetCache = (field) => field.dispatchEvent(new Event('unsignedprecisionchange'));
  const canonical = () => {
    if (source.value === 'metric') return measurementMath.fraction(metric.value);
    if (kind === 'height') { const amount = measurementMath.fraction(inches.value); return amount ? measurementMath.multiply(amount, 254n, 100n) : null; }
    if (!pounds.value && !ounces.value) return null;
    const lb = measurementMath.fraction(pounds.value || '0'), oz = measurementMath.fraction(ounces.value || '0');
    return lb && oz ? measurementMath.multiply(measurementMath.sum(measurementMath.multiply(lb, 16n), oz), 28349523125n, 1000000000000n) : null;
  };
  const valid = () => {
    const bad = source.value === 'imperial' && ounces && value(ounces) !== null && value(ounces) >= 16;
    ounces?.setCustomValidity(bad ? 'Ounces must be from 0 to 15.9. Enter whole pounds in the pounds box.' : '');
    return !bad;
  };
  const show = (target) => {
    const amount = canonical();
    if (target !== source.value) {
      if (target === 'metric') { metric.value = amount === null ? '' : measurementMath.fixed(amount, kind === 'weight' ? 3 : 1); resetCache(metric); }
      else if (kind === 'weight') {
        [pounds.value, ounces.value] = amount === null ? ['', ''] : measurementMath.weightParts(amount);
        resetCache(pounds); resetCache(ounces);
      } else { inches.value = amount === null ? '' : measurementMath.fixed(measurementMath.multiply(amount, 100n, 254n), 1); resetCache(inches); }
    }
    metricPanel.hidden = target !== 'metric'; imperialPanel.hidden = target !== 'imperial';
    help.textContent = kind === 'weight' ? (target === 'metric' ? 'Up to three decimal places (0.001 kg = 1 g).' : 'Whole pounds and ounces to one decimal place (0–15.9 oz).') : (target === 'metric' ? 'One decimal place (0.1 cm = 1 mm).' : 'Inches to one decimal place.');
    equivalent.textContent = amount === null ? '' : target === 'imperial' ? `≈ ${measurementMath.fixed(amount, kind === 'weight' ? 3 : 1)} ${kind === 'weight' ? 'kg' : 'cm'}` : kind === 'weight' ? `≈ ${measurementMath.weightParts(amount).join(' lb ')} oz` : `≈ ${measurementMath.fixed(measurementMath.multiply(amount, 100n, 254n), 1)} in`;
  };
  group.measurementControl = {show, valid};
  const edited = () => { source.value = displayedMeasurementUnits; valid(); show(displayedMeasurementUnits); };
  inputs.forEach((field) => { field.addEventListener('input', edited); field.addEventListener('change', edited); });
  const clear = $('[data-measurement-clear]', group); clear.hidden = false;
  clear.addEventListener('click', () => { inputs.forEach((field) => { field.value = ''; resetCache(field); }); source.value = displayedMeasurementUnits; valid(); show(displayedMeasurementUnits); });
  valid(); show(displayedMeasurementUnits);
});
if (measurementToggle) {
  measurementToggle.disabled = false;
  measurementToggle.addEventListener('change', () => {
    const target = measurementToggle.value;
    const invalid = measurementGroups.find((item) => !item.measurementControl.valid());
    if (invalid) { measurementToggle.value = displayedMeasurementUnits; $('[name="weight_oz"]', invalid)?.reportValidity(); return; }
    displayedMeasurementUnits = target;
    measurementGroups.forEach((item) => item.measurementControl.show(target));
    document.cookie = `tailtrails_units=${target}; Path=/; Max-Age=31536000; SameSite=Lax${window.location.protocol === 'https:' ? '; Secure' : ''}`;
  });
}

};
initializeQuantityControls();

// In-place profile measurement display.
$$('[data-display-measurement-units]').forEach((select) => {
  select.disabled = false;
  select.addEventListener('change', () => {
    const units = select.value;
    if (!['metric', 'imperial'].includes(units)) return;
    $$('[data-display-measurement]').forEach((value) => { value.textContent = value.dataset[units]; });
    document.cookie = `tailtrails_units=${units}; Path=/; Max-Age=31536000; SameSite=Lax${window.location.protocol === 'https:' ? '; Secure' : ''}`;
    const url = new URL(window.location.href); url.searchParams.set('units', units);
    $$('a[href]').forEach((link) => {
      const target = new URL(link.href, window.location.href);
      if (target.origin === url.origin && target.searchParams.has('units')) { target.searchParams.set('units', units); link.href = String(target); }
    });
    window.history.replaceState(window.history.state, '', url);
  });
});

// Keep large crop batches compact while preserving every crop input for one save.
const cropCards = $$('[data-photo-cropper]');
if(cropCards.length > 1){
  const list=$('.batch-crop-list'); const nav=document.createElement('nav'); nav.className='crop-step-nav'; nav.setAttribute('aria-label','Photo crop pages');
  const prev=document.createElement('button'), next=document.createElement('button'), label=document.createElement('span');
  prev.type=next.type='button';prev.className=next.className='button ghost';prev.textContent='Previous photo';next.textContent='Next photo';label.setAttribute('aria-live','polite');
  let index=0;
  const show=()=>{cropCards.forEach((card,i)=>{card.hidden=i!==index;});label.textContent=`Photo ${index+1} of ${cropCards.length}`;prev.disabled=index===0;next.disabled=index===cropCards.length-1;window.dispatchEvent(new Event('resize'));};
  prev.addEventListener('click',()=>{index--;show();});next.addEventListener('click',()=>{index++;show();});nav.append(prev,label,next);list.before(nav);show();
}

const photoReviewSync = new WeakMap();
const initializePhotoReviewGroups = (root = document) => $$('[data-photo-review-group]', root).forEach(group => {
  const selectAll = $('[data-select-photo-group]', group);
  const photos = $$('input[name="photo"]', group);
  if (!selectAll) return;
  selectAll.closest('label').hidden = false;
  const syncSelection = () => {
    const selected = photos.filter(photo => photo.checked).length;
    selectAll.checked = selected === photos.length;
    selectAll.indeterminate = selected > 0 && selected < photos.length;
  };
  selectAll.addEventListener('change', () => {
    photos.forEach(photo => { photo.checked = selectAll.checked; });
    syncSelection();
  });
  group.addEventListener('change', syncSelection);
  photoReviewSync.set(group, syncSelection);
  syncSelection();
});
initializePhotoReviewGroups();
window.addEventListener('pageshow', () => {
  $$('[data-photo-review-group]').forEach(group => photoReviewSync.get(group)?.());
});
document.addEventListener('results-replacing', event => {
  $$('[data-search-picker]', event.target).forEach(picker => searchPickerCleanup.get(picker)?.());
});
document.addEventListener('results-updated', event => {
  initializeSearchPickers(event.target);
  initializePhotoReviewGroups(event.target);
});
