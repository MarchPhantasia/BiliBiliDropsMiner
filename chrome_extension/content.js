const SYNC_FRAGMENT_KEY = 'bdm_cookie_sync';

function requestIdFromLocation() {
  const fragment = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash;
  const requestId = new URLSearchParams(fragment).get(SYNC_FRAGMENT_KEY);
  return /^[A-Za-z0-9_-]{16,128}$/.test(requestId || '') ? requestId : null;
}

function showResult(message, ok) {
  const render = () => {
    const banner = document.createElement('div');
    banner.textContent = message;
    banner.setAttribute('role', 'status');
    Object.assign(banner.style, {
      position: 'fixed',
      top: '18px',
      left: '50%',
      transform: 'translateX(-50%)',
      zIndex: '2147483647',
      padding: '12px 18px',
      borderRadius: '8px',
      color: '#fff',
      background: ok ? '#16803c' : '#c93737',
      boxShadow: '0 4px 16px rgba(0, 0, 0, .24)',
      font: '14px/1.4 system-ui, sans-serif',
    });
    document.documentElement.appendChild(banner);
    setTimeout(() => banner.remove(), 6000);
  };
  if (document.documentElement) render();
  else document.addEventListener('DOMContentLoaded', render, {once: true});
}

const processedRequests = new Set();

function runSyncFromLocation() {
  const requestId = requestIdFromLocation();
  if (!requestId || processedRequests.has(requestId)) return;
  processedRequests.add(requestId);
  history.replaceState(null, '', `${location.pathname}${location.search}`);
  chrome.runtime.sendMessage(
    {type: 'sync_cookie', requestId},
    (response) => {
      if (chrome.runtime.lastError) {
        showResult(`Bilibili Drops Miner 插件错误：${chrome.runtime.lastError.message}`, false);
        return;
      }
      if (!response?.ok) {
        showResult(response?.error || 'Cookie 同步失败', false);
        return;
      }
      showResult(`已同步 ${response.saved_count} 项登录 Cookie，可以返回应用。`, true);
    },
  );
}

window.addEventListener('hashchange', runSyncFromLocation);
runSyncFromLocation();
