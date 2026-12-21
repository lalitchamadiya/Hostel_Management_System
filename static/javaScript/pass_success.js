(() => {
    const dialog = document.querySelector('.pass-success');
    if (!dialog?.showModal || dialog.open) return;

    const duration = 3200;
    dialog.style.setProperty('--pass-duration', duration + 'ms');
    dialog.showModal();

    const close = () => dialog.close();
    const timer = setTimeout(close, duration);
    // A restored browser history entry must not look like a new approval.
    window.addEventListener('pagehide', close, {once: true});
    dialog.addEventListener('close', () => {
        clearTimeout(timer);
        window.removeEventListener('pagehide', close);
    }, {once: true});
})();
