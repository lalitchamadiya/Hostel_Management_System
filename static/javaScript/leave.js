(() => {
    const root = document.querySelector('.lv');
    root.addEventListener('click', event => {
        const open = event.target.closest('[data-open]');
        if (open) document.getElementById(open.dataset.open).showModal();
        const close = event.target.closest('[data-close]');
        if (close) close.closest('dialog').close();
    });
    root.addEventListener('submit', event => {
        const question = event.submitter?.dataset.confirm;
        if (question && !window.confirm(question)) event.preventDefault();
    });
    const start = root.querySelector('[name="leave_date"]');
    const end = root.querySelector('[name="return_date"]');
    if (start && end) {
        const setMin = () => { end.min = start.value > start.min ? start.value : start.min; };
        start.addEventListener('change', setMin);
        setMin();
    }
})();
