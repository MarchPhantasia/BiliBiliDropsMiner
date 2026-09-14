const NATIVE_HOST = 'com.mi0e.bilibili_drops_miner';
const COOKIE_NAMES = new Set([
  'SESSDATA',
  'bili_jct',
  'DedeUserID',
  'DedeUserID__ckMd5',
  'buvid3',
  'b_nut',
  'sid',
]);

function setBadge(text, color) {
  chrome.action.setBadgeText({text});
  chrome.action.setBadgeBackgroundColor({color});
  setTimeout(() => chrome.action.setBadgeText({text: ''}), 4000);
}

async function readBilibiliCookies() {
  const cookies = await chrome.cookies.getAll({domain: '.bilibili.com'});
  return cookies
    .filter((cookie) => COOKIE_NAMES.has(cookie.name) && cookie.value)
    .map(({name, value}) => ({name, value}));
}

async function sendToNativeHost(message) {
  const response = await chrome.runtime.sendNativeMessage(NATIVE_HOST, message);
  if (!response || !response.ok) {
    throw new Error(response?.error || '本机通信组件没有接受 Cookie');
  }
  return response;
}

async function syncCookie(requestId = null) {
  try {
    const cookies = await readBilibiliCookies();
    const message = requestId
      ? {type: 'sync_bilibili_cookies', request_id: requestId, cookies}
      : {type: 'save_bilibili_cookies', cookies};
    const response = await sendToNativeHost(message);
    setBadge('OK', '#16803c');
    return response;
  } catch (error) {
    setBadge('!', '#c93737');
    throw error;
  }
}

chrome.action.onClicked.addListener(() => {
  syncCookie().catch(() => {});
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type !== 'sync_cookie' || typeof message.requestId !== 'string') {
    return false;
  }
  syncCookie(message.requestId)
    .then((response) => sendResponse(response))
    .catch((error) => sendResponse({ok: false, error: error.message}));
  return true;
});
