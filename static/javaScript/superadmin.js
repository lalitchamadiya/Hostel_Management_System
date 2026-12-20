(() => {
  const page = document.querySelector('.sa-page');
  const status = document.getElementById('live-refresh-status');
  const badge = page.querySelector('.badge-live');
  const initial = JSON.parse(document.getElementById('dashboard-data').textContent);
  const counts = new Intl.NumberFormat('en-IN');
  const withPaise = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const formatMoney = amount => '₹' + (Number.isInteger(amount) ? counts : withPaise).format(amount);
  const charts = {};

  function renderChart(id, labels, values, colors) {
    const canvas = document.getElementById(id);
    const empty = canvas.nextElementSibling;
    const hasData = values.some(value => value > 0);
    canvas.hidden = !hasData || !window.Chart;
    empty.hidden = !canvas.hidden;
    if (!hasData) return;

    const revenue = id === 'revenueChart';
    const summary = labels.map((label, i) =>
      label + ' ' + (revenue ? formatMoney(values[i]) : values[i])
    ).join(' · ');
    canvas.setAttribute('aria-label', summary);
    if (!window.Chart) {
      empty.textContent = summary;
      return;
    }

    const chart = charts[id];
    if (chart) {
      chart.data.labels = labels;
      chart.data.datasets[0].data = values;
      chart.update('none');
      return;
    }

    const options = {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: { legend: { display: false } },
    };
    if (revenue) {
      options.scales = {
        x: { grid: { display: false }, ticks: { color: '#52647c' } },
        y: {
          beginAtZero: true,
          grid: { color: '#e9eef5' },
          ticks: { maxTicksLimit: 6, color: '#52647c', callback: formatMoney },
        },
      };
      options.plugins.tooltip = { callbacks: { label: item => formatMoney(item.raw) } };
    } else {
      options.cutout = '68%';
    }
    charts[id] = new Chart(canvas, {
      type: revenue ? 'bar' : 'doughnut',
      data: {
        labels,
        datasets: [{
          data: values, backgroundColor: colors, borderWidth: revenue ? 0 : 2,
          borderRadius: revenue ? 6 : 0, maxBarThickness: 52,
        }],
      },
      options,
    });
  }

  function updateDashboard(stats) {
    page.querySelectorAll('[data-stat]').forEach(el => {
      el.textContent = counts.format(stats[el.dataset.stat]);
    });
    document.getElementById('kpi-occupancy-progress').style.width = stats.occupancy_pct + '%';
    const pct = stats.disk_pct;
    const disk = document.getElementById('kpi-disk-pct-text');
    const state = pct == null ? 'neutral' : pct > 90 ? 'danger' : pct > 75 ? 'warning' : 'success';
    disk.className = 'badge s-' + state;
    disk.textContent = pct == null ? 'Unavailable' : pct + '%';
    document.getElementById('disk-details').hidden = pct == null;
    if (pct != null) {
      document.getElementById('kpi-disk-text').textContent =
        stats.disk_used_gb + ' GB of ' + stats.disk_total_gb + ' GB used';
      document.getElementById('kpi-disk-progress').style.width = pct + '%';
    }

    if (stats.can_view_fees) {
      page.querySelectorAll('[data-money]').forEach(el => {
        const text = formatMoney(stats[el.dataset.money]);
        el.textContent = text;
        el.classList.toggle('is-long', text.length > 8);
      });
      const labels = stats.monthly_labels;
      document.getElementById('revenue-period').textContent = labels[0] + ' – ' + labels[5];
      renderChart('revenueChart', labels, stats.monthly_data, '#3976e9');
    }
    renderChart('genderChart', ['Male', 'Female', 'Other'],
      [stats.gender_male, stats.gender_female, stats.gender_other], ['#2563eb', '#7c3aed', '#087e98']);
    renderChart('bedChart', ['Occupied', 'Vacant'],
      [stats.occupied_beds, stats.vacant_beds], ['#09865a', '#cbd5e1']);
  }

  updateDashboard(initial);
  const interval = 15000;
  let delay = interval;
  let timer = setTimeout(refresh, interval);
  let loading = false;

  async function refresh() {
    if (document.hidden || loading) return;
    loading = true;
    try {
      const response = await fetch(page.dataset.statsUrl, {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store',
      });
      if (!response.ok) throw new Error(response.status);
      const stats = await response.json();
      if (stats.can_view_fees !== initial.can_view_fees) {
        window.location.reload();
        return;
      }
      updateDashboard(stats);
      status.textContent = 'Updated ' + new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
      badge.textContent = 'Live';
      badge.classList.remove('is-stale');
      delay = interval;
    } catch (error) {
      badge.textContent = 'Reconnecting';
      badge.classList.add('is-stale');
      delay = Math.min(delay * 1.5, 120000);
    } finally {
      loading = false;
      if (!document.hidden) timer = setTimeout(refresh, delay);
    }
  }

  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (!document.hidden) refresh();
  });
})();

// Keep normal pagination available if a table cannot scroll or loading fails.
(() => {
  const container = document.getElementById('audit-logs-table-container');
  const tbody = container.querySelector('tbody');
  const pagination = document.getElementById('audit-logs-pagination');
  const spinner = document.getElementById('logs-loading-spinner');
  const end = document.getElementById('logs-no-more');
  const url = new URL(window.location.href);
  let page = Number(pagination.dataset.page);
  let loading = false;

  function moveModals() {
    tbody.querySelectorAll('.modal').forEach(modal => document.body.appendChild(modal));
  }
  moveModals();
  if (page !== 1 || pagination.dataset.hasNext !== 'true' || container.scrollHeight <= container.clientHeight) return;
  pagination.hidden = true;
  container.addEventListener('scroll', loadMore);

  async function loadMore() {
    if (loading || container.scrollHeight - container.scrollTop > container.clientHeight + 40) return;
    loading = true;
    spinner.style.display = 'block';
    url.searchParams.set('ajax', '1');
    url.searchParams.set('log_page', page + 1);
    try {
      const response = await fetch(url);
      if (!response.ok) throw new Error(response.status);
      const data = await response.json();
      tbody.insertAdjacentHTML('beforeend', data.html);
      moveModals();
      page++;
      if (!data.has_next) {
        container.removeEventListener('scroll', loadMore);
        end.style.display = 'block';
      }
    } catch (error) {
      container.removeEventListener('scroll', loadMore);
      pagination.hidden = false;
    } finally {
      spinner.style.display = 'none';
      loading = false;
    }
  }
})();
