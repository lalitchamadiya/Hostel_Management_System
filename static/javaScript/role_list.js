(() => {
    const table = document.getElementById('roleTable');
    const search = document.getElementById('roleSearchInput');
    const status = document.getElementById('roleStatus');
    const rows = Array.from(table.tBodies[0].rows, row => ({
        row,
        name: row.querySelector('.role-name').textContent,
        description: row.querySelector('.roles-description span')?.textContent || '',
    }));

    function filterRoles() {
        const query = search.value.trim().toLowerCase();
        let count = 0;
        for (const {row, name, description} of rows) {
            const matches = name.toLowerCase().includes(query) || description.toLowerCase().includes(query);
            row.hidden = !matches || (status.value !== '' && row.dataset.status !== status.value);
            if (!row.hidden) count++;
        }
        document.getElementById('visibleRoleCount').textContent = count;
        document.getElementById('roleNoMatches').hidden = count > 0;
    }

    search.addEventListener('input', filterRoles);
    status.addEventListener('change', filterRoles);
    window.addEventListener('pageshow', filterRoles);
    document.getElementById('roleReset').addEventListener('click', () => {
        search.value = '';
        status.value = '';
        filterRoles();
        search.focus();
    });

    const dialog = document.getElementById('roleDialog');
    const form = dialog.querySelector('form');
    const input = document.getElementById('roleCopyName');
    const cancel = form.querySelector('[type="button"]');
    const submit = form.querySelector('[type="submit"]');
    cancel.addEventListener('click', () => dialog.close());

    table.addEventListener('click', event => {
        const button = event.target.closest('button[data-clone], button[data-delete]');
        if (!button) return;
        const name = button.closest('tr').querySelector('.role-name').textContent;
        const cloning = button.hasAttribute('data-clone');
        form.action = button.dataset.clone || button.dataset.delete;
        submit.className = cloning ? 'btn btn-primary' : 'btn btn-danger';
        submit.textContent = cloning ? 'Clone role' : 'Delete role';
        document.getElementById('roleDialogTitle').textContent = submit.textContent;
        document.getElementById('roleDialogHelp').textContent = cloning
            ? `Copy all permissions from “${name}”. Users will stay in their current role.`
            : `Delete “${name}” and its permissions? This cannot be undone.`;
        input.disabled = input.hidden = input.labels[0].hidden = !cloning;
        const suffix = ' (Copy)';
        input.value = cloning ? name.slice(0, input.maxLength - suffix.length) + suffix : '';
        dialog.showModal();
        if (cloning) input.select();
        else cancel.focus();
    });
})();
