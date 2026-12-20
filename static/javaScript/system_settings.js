document.addEventListener('DOMContentLoaded', () => {
    const save = document.getElementById('save-all-settings-btn');
    const form = save.form;
    const errors = document.getElementById('settings-errors');
    const preview = document.getElementById('brand-preview');

    if (preview) {
        const sources = {};
        function updateImage(img, src) {
            if (src) img.src = src;
            else img.removeAttribute('src');
            img.hidden = !src;
            img.nextElementSibling.hidden = Boolean(src);
        }

        function updateNames() {
            const name = form.elements.system_name.value.trim() || 'Apex Hostel';
            preview.querySelectorAll('[data-brand-name]').forEach(el => { el.textContent = name; });
            preview.querySelector('[data-brand-org]').textContent = form.elements.organization_name.value.trim();
        }
        form.elements.system_name.addEventListener('input', updateNames);
        form.elements.organization_name.addEventListener('input', updateNames);
        updateNames();

        form.querySelectorAll('.brand-asset').forEach(card => {
            const name = card.dataset.asset;
            const input = form.elements[name];
            const clear = form.elements[name + '-clear'];
            const pick = card.querySelector('.brand-pick span');
            const remove = card.querySelector('.brand-remove');
            const img = card.querySelector('img');
            const hint = card.querySelector('.brand-hint');
            const empty = card.querySelector('.brand-empty');
            const initial = img.getAttribute('src');
            const hasSaved = !remove.hidden;
            const help = hint.textContent;
            const placeholder = empty.cloneNode(true);
            let objectUrl;

            function render() {
                const file = input.files[0];
                const removing = !clear.disabled;
                const changed = Boolean(file) || removing;
                if (objectUrl) URL.revokeObjectURL(objectUrl);
                objectUrl = file ? URL.createObjectURL(file) : null;
                sources[name] = removing ? null : objectUrl || initial;
                updateImage(img, sources[name]);
                if (removing) empty.textContent = 'Removed on save';
                else empty.replaceChildren(...placeholder.cloneNode(true).childNodes);
                hint.textContent = file ? file.name : help;
                pick.textContent = file || (hasSaved && !removing) ? 'Replace' : 'Upload';
                remove.hidden = !hasSaved && !changed;
                remove.querySelector('i').className = changed ? 'bi bi-arrow-counterclockwise' : 'bi bi-trash3';
                remove.querySelector('span').textContent = changed ? 'Undo' : 'Remove';

                updateImage(preview.querySelector('.brand-tab img'), sources.favicon);
                updateImage(preview.querySelector('.brand-preview-body img'), sources.logo || sources.favicon);
            }

            img.addEventListener('error', () => {
                if (!img.hasAttribute('src')) return;
                updateImage(img, null);
                empty.textContent = 'Preview unavailable';
            });
            input.addEventListener('change', () => {
                if (input.files.length) clear.disabled = true;
                render();
            });
            remove.addEventListener('click', () => {
                if (input.files.length) input.value = '';
                else clear.disabled = !clear.disabled;
                render();
            });
            render();
        });
        preview.querySelectorAll('img').forEach(img => {
            img.addEventListener('error', () => updateImage(img, null));
        });
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (save.disabled) return;
        const original = save.innerHTML;
        errors.hidden = true;
        save.disabled = true;
        save.innerHTML = '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Saving…';

        try {
            const response = await fetch(window.location.href, {
                method: 'POST',
                body: new FormData(form),
                headers: {'X-Requested-With': 'XMLHttpRequest'}
            });
            const result = await response.json();
            if (!response.ok || result.status !== 'success') {
                errors.replaceChildren();
                for (const [name, messages] of Object.entries(result.errors || {})) {
                    const label = name.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
                    for (const {message} of messages) {
                        const line = document.createElement('div');
                        line.textContent = name === '__all__' ? message : label + ' — ' + message;
                        errors.appendChild(line);
                    }
                }
                if (!errors.childElementCount) errors.textContent = 'Could not save your changes. Please try again.';
            } else {
                if (form.elements.dark_mode_default) {
                    localStorage.setItem('hms_theme', result.dark_mode_default ? 'dark' : 'light');
                }
                window.location.reload();
                return;
            }
        } catch {
            errors.textContent = 'Could not confirm the save. Check your connection and try again.';
        }
        errors.hidden = false;
        errors.focus();
        save.disabled = false;
        save.innerHTML = original;
    });
});
