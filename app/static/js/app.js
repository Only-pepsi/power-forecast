/* 台账公共骨架：配色、取数、图表实例、三态提示。
   页面只保留自己的渲染逻辑；新增页面直接复用，别再复制这段。 */
const Ledger = (() => {
  const C = {
    axis: '#7A6F5E', rule: '#D5CBB6', grid: '#E6DECD', ink: '#463F36',
    steel: '#2E4A63', rust: '#A33A2C', sand: '#B6A98F', green: '#3C6B4E',
    paper: '#FAF7F0', tip: 'rgba(33, 29, 24, 0.94)'
  };
  const byId = id => document.getElementById(id);
  const fmt = value => Number(value).toLocaleString('zh-CN');
  const blank = (cols, text) =>
    '<tr><td colspan="' + cols + '" class="table-empty">' + text + '</td></tr>';

  async function getJson(url) {
    const response = await fetch(url);
    let data = {};
    try { data = await response.json(); } catch (err) { data = {}; }
    if (!response.ok) {
      throw new Error(data.message || '请求失败（' + response.status + '）');
    }
    return data;
  }

  function clearError() { byId('error').hidden = true; }

  function error(message) {
    const el = byId('error');
    el.textContent = message;
    el.hidden = false;
  }

  /* 图表实例 + 加载/空/失败三态。loading 文案写死在各页面语义里 */
  function view(chartId, loadingText) {
    const el = byId(chartId);
    const instance = echarts.init(el);
    window.addEventListener('resize', () => instance.resize());
    return {
      el,
      loading() {
        el.hidden = false;
        instance.resize();
        instance.showLoading({
          text: loadingText, color: C.rust, textColor: C.axis,
          maskColor: 'rgba(250, 247, 240, 0.78)',
          fontSize: 12, spinnerRadius: 8, lineWidth: 1.5
        });
      },
      render(option) {
        instance.hideLoading();
        instance.setOption(option, true);
      },
      empty(noteEl) {
        instance.hideLoading();
        instance.clear();
        el.hidden = true;
        if (noteEl) { noteEl.hidden = false; }
      },
      fail() {
        instance.hideLoading();
        instance.clear();
        el.hidden = true;
      }
    };
  }

  /* 台账直角坐标系：统一 tooltip / 网格 / 轴，页面只给类目与系列 */
  function option(config) {
    const series = config.series || [];
    const legend = config.legend;
    return {
      color: series.map(item => item.color),
      tooltip: {
        trigger: 'axis',
        backgroundColor: C.tip, borderWidth: 0, padding: [8, 12],
        textStyle: { color: C.paper, fontSize: 12 },
        axisPointer: { lineStyle: { color: C.sand, width: 1 } }
      },
      legend: legend ? {
        top: 0, right: 0, itemWidth: 10, itemHeight: 10,
        textStyle: { color: C.ink, fontSize: 12 }, data: legend
      } : undefined,
      grid: {
        left: 8, right: 20, top: legend ? 40 : 28, bottom: 4,
        containLabel: true
      },
      xAxis: {
        type: 'category',
        data: config.categories,
        boundaryGap: Boolean(config.boundaryGap),
        axisLine: { lineStyle: { color: C.rule } },
        axisTick: { show: false },
        axisLabel: {
          rotate: 45, color: C.axis, fontSize: 11, hideOverlap: true
        }
      },
      yAxis: {
        type: 'value',
        name: config.name || 'kWh',
        nameTextStyle: { color: C.axis, fontSize: 11, padding: [0, 0, 6, 0] },
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: C.axis, fontSize: 11, formatter: fmt },
        splitLine: { lineStyle: { color: C.grid } }
      },
      series: series.map(item => Object.assign({}, item, {
        itemStyle: item.itemStyle || { color: item.color }
      }))
    };
  }

  /* 输入企业号时显示别名；返回刷新函数，提交前可直接调用 */
  function alias(inputId, labelId) {
    const input = byId(inputId);
    const label = byId(labelId);
    async function apply() {
      const userId = input.value.trim();
      if (!userId) {
        label.textContent = '未选择';
        return;
      }
      try {
        const data = await getJson('/api/profile?user_id=' + encodeURIComponent(userId));
        label.textContent = data.alias
          ? data.alias + '（user_id ' + data.user_id + '）'
          : 'user_id ' + userId;
      } catch (err) {
        label.textContent = 'user_id ' + userId;
      }
    }
    input.addEventListener('input', apply);
    return apply;
  }

  return {
    C, byId, fmt, blank, getJson, clearError, error, view, option, alias
  };
})();
