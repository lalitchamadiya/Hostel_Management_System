/* =========================================================
   HMS – Centralized Theme Management System
   Handles Theme Color, Light/Dark/System Toggle, Anti-Flash,
   Live In-Memory Variable Updates, Debounce Guard, and Persistence
   ========================================================= */
(function () {
  var THEME_KEY = 'hms_theme';
  var lastToggleTime = 0;

  function getSystemTheme() {
    return (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
  }

  function hexToRgb(hex) {
    if (!hex) return '99, 102, 241';
    var clean = hex.trim().replace('#', '');
    if (clean.length === 3) {
      clean = clean.split('').map(function(c) { return c + c; }).join('');
    }
    if (clean.length !== 6) return '99, 102, 241';
    var r = parseInt(clean.substring(0, 2), 16);
    var g = parseInt(clean.substring(2, 4), 16);
    var b = parseInt(clean.substring(4, 6), 16);
    return isNaN(r) || isNaN(g) || isNaN(b) ? '99, 102, 241' : (r + ', ' + g + ', ' + b);
  }

  function hexToHover(hex) {
    if (!hex) return '#4f46e5';
    var clean = hex.trim().replace('#', '');
    if (clean.length === 3) {
      clean = clean.split('').map(function(c) { return c + c; }).join('');
    }
    if (clean.length !== 6) return '#4f46e5';
    var r = Math.max(0, Math.floor(parseInt(clean.substring(0, 2), 16) * 0.85));
    var g = Math.max(0, Math.floor(parseInt(clean.substring(2, 4), 16) * 0.85));
    var b = Math.max(0, Math.floor(parseInt(clean.substring(4, 6), 16) * 0.85));
    var toHex = function(n) { var s = n.toString(16); return s.length === 1 ? '0' + s : s; };
    return '#' + toHex(r) + toHex(g) + toHex(b);
  }

  // Update dynamic CSS variables in real time (for live previews and color pickers)
  window.updateDynamicThemeColor = function(hex) {
    if (!hex) return;
    var root = document.documentElement;
    var rgb = hexToRgb(hex);
    var hover = hexToHover(hex);

    root.style.setProperty('--theme-hex', hex);
    root.style.setProperty('--theme-hex-rgb', rgb);
    root.style.setProperty('--theme-hex-hover', hover);
    root.style.setProperty('--theme-hex-glow', 'rgba(' + rgb + ', 0.35)');
    root.style.setProperty('--theme-hex-subtle', 'rgba(' + rgb + ', 0.12)');
    root.style.setProperty('--primary', hex);
    root.style.setProperty('--primary-rgb', rgb);
    root.style.setProperty('--primary-hover', hover);
    root.style.setProperty('--primary-glow', 'rgba(' + rgb + ', 0.35)');

    // Sync meta theme-color tag
    var metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', hex);
  };

  // Global theme applicator (Dark / Light / System)
  window.applyThemeMode = function (theme) {
    var actualTheme = theme;
    if (theme === 'system') {
      actualTheme = getSystemTheme();
    }
    if (actualTheme !== 'dark' && actualTheme !== 'light') {
      actualTheme = 'light';
    }

    document.documentElement.setAttribute('data-theme', actualTheme);
    try {
      localStorage.setItem(THEME_KEY, actualTheme);
    } catch (e) {}

    // Sync all theme icons (Sun shows in dark mode to switch to light; Moon in light mode to switch to dark)
    var icons = document.querySelectorAll('#themeIcon, .theme-icon');
    icons.forEach(function(icon) {
      if (actualTheme === 'dark') {
        icon.className = 'bi bi-sun-fill text-warning';
      } else {
        icon.className = 'bi bi-moon-fill text-primary';
      }
    });

    // Sync all theme toggle button titles / accessibility attributes
    var buttons = document.querySelectorAll('#themeToggleBtn, .theme-toggle-btn');
    buttons.forEach(function(btn) {
      var titleText = actualTheme === 'dark' ? 'Switch to Light Theme' : 'Switch to Dark Theme';
      btn.setAttribute('title', titleText);
      btn.setAttribute('aria-label', titleText);
    });

    // Sync all theme labels
    var labels = document.querySelectorAll('#themeLabel, .theme-label');
    labels.forEach(function(label) {
      label.textContent = actualTheme.charAt(0).toUpperCase() + actualTheme.slice(1);
    });

    // Dispatch custom event for widgets/charts to adapt
    try {
      window.dispatchEvent(new CustomEvent('hms:themechange', { detail: { theme: actualTheme } }));
    } catch (e) {}
  };

  // Direct toggle between dark and light with 300ms debounce guard
  window.themeToggleHandler = function(e) {
    if (e) {
      if (typeof e.preventDefault === 'function') e.preventDefault();
      if (typeof e.stopPropagation === 'function') e.stopPropagation();
    }
    var now = Date.now();
    if (now - lastToggleTime < 300) return;
    lastToggleTime = now;

    var current = document.documentElement.getAttribute('data-theme') || localStorage.getItem(THEME_KEY) || window.HMS_SERVER_DEFAULT_THEME || 'light';
    var target = (current === 'dark') ? 'light' : 'dark';
    window.applyThemeMode(target);
  };

  // Global event delegation for theme toggle buttons
  document.addEventListener('click', function(e) {
    var btn = e.target.closest('#themeToggleBtn, .theme-toggle-btn');
    if (btn) {
      window.themeToggleHandler(e);
    }
  });

  // Listen for system preference changes
  if (window.matchMedia) {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
      if (localStorage.getItem(THEME_KEY) === 'system') {
        window.applyThemeMode('system');
      }
    });
  }

  // Initial setup: resolve stored preference or system default
  var defaultTheme = window.HMS_SERVER_DEFAULT_THEME || 'light';
  var initialTheme = localStorage.getItem(THEME_KEY) || defaultTheme;
  window.applyThemeMode(initialTheme);

  // Re-verify on DOM ready
  document.addEventListener('DOMContentLoaded', function () {
    var stored = localStorage.getItem(THEME_KEY) || window.HMS_SERVER_DEFAULT_THEME || 'light';
    window.applyThemeMode(stored);
  });
})();
