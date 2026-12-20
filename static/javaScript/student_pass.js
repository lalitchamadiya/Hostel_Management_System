(() => {
    const ticket = document.querySelector('[data-status-url]');
    const notice = ticket.querySelector('.sp-sync');
    const {statusUrl, leaveStatus, passId} = ticket.dataset;
    let timer;
    let checking = false;

    async function checkPass() {
        clearTimeout(timer);
        if (document.hidden || checking) return;
        checking = true;
        try {
            const response = await fetch(statusUrl, {cache: 'no-store', headers: {'X-Requested-With': 'XMLHttpRequest'}});
            if (response.redirected || response.status === 403) {
                window.location.reload();
                return;
            }
            if (!response.ok) throw new Error();
            const state = await response.json();
            if (state.leave_status !== leaveStatus || String(state.pass_id || '') !== passId) {
                window.location.reload();
                return;
            }
            notice.textContent = '';
        } catch {
            notice.textContent = 'Unable to refresh this pass. Retrying…';
        } finally {
            checking = false;
            if (!document.hidden) timer = setTimeout(checkPass, 8000);
        }
    }

    document.addEventListener('visibilitychange', checkPass);
    window.addEventListener('pageshow', event => { if (event.persisted) checkPass(); });
    timer = setTimeout(checkPass, 8000);
})();
