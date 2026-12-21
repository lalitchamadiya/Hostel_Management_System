(() => {
    const form = document.getElementById('pass-lookup');
    const button = document.getElementById('scan-start');
    const message = document.getElementById('scan-message');
    let camera;
    let submitted = false;

    function decode(text) {
        if (submitted) return;
        let token = text.trim();
        try {
            if (token.startsWith('{')) token = JSON.parse(token).token;
            else if (token.includes('/scan/')) token = new URL(token, location.href).pathname.split('/').filter(Boolean).pop();
        } catch {
            token = '';
        }
        if (typeof token !== 'string' || !/^(GP-[a-z0-9-]{1,47}|[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12})$/i.test(token)) {
            message.textContent = 'Unrecognized code. Scan a hostel gate pass.';
            return;
        }
        // Always submit to our own lookup page. A scanned URL is never a navigation target.
        submitted = true;
        form.elements.token.value = token;
        form.requestSubmit();
    }

    function loadScanner() {
        return new Promise((resolve, reject) => {
            if (window.Html5Qrcode) return resolve();
            const script = document.createElement('script');
            script.src = 'https://cdn.jsdelivr.net/npm/html5-qrcode@2.3.8/html5-qrcode.min.js';
            script.onload = resolve;
            script.onerror = reject;
            document.head.appendChild(script);
        });
    }

    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            if (camera) {
                await camera.stop();
                camera.clear();
                camera = null;
                message.textContent = '';
            } else {
                message.textContent = 'Starting camera…';
                await loadScanner();
                camera = new Html5Qrcode('scan-reader');
                await camera.start({facingMode: 'environment'}, {fps: 8}, decode);
                message.textContent = 'Hold the code in front of the camera.';
            }
        } catch {
            camera = null;
            message.textContent = 'Camera unavailable. Allow camera access or enter the pass number.';
        } finally {
            button.disabled = false;
            button.textContent = camera ? 'Stop camera' : 'Scan QR';
        }
    });
    window.addEventListener('pagehide', () => {
        if (camera?.isScanning) camera.stop().catch(() => {});
    });
})();
