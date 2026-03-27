importScripts('config.js');

console.log('QA-talyst Extension: Background script loading at', new Date().toISOString());

let panelState = {
  selectedXPaths: [],
  captureMode: false,
  lastSavedSessionId: null
};

chrome.runtime.onInstalled.addListener((details) => {
   console.log('QA-talyst Extension: Installed', details);
  
  try {
    chrome.storage.local.get(['captureCount']).then(result => {
      if (result.captureCount === undefined) {
        chrome.storage.local.set({ captureCount: 0 }).catch(error => {
          console.log('Error initializing storage:', error);
        });
      }
    }).catch(error => {
      console.log('Error initializing storage:', error);
    });
  } catch (error) {
    console.log('Error initializing storage:', error);
  }
});

chrome.runtime.onStartup.addListener(() => {
   console.log('QA-talyst Extension: Started');
 });

chrome.storage.local.get(['panelState']).then((result) => {
  if (result.panelState && typeof result.panelState === 'object') {
    panelState = { ...panelState, ...result.panelState };
    console.log('Panel state restored from storage:', panelState);
  }
}).catch((error) => {
  console.warn('Failed to restore panel state from storage:', error);
});

function persistPanelState() {
  return chrome.storage.local.set({ panelState }).catch((error) => {
    console.warn('Failed to persist panel state:', error);
  });
}

// Handle keyboard commands
chrome.commands.onCommand.addListener((command) => {
  console.log('Command received:', command);

  if (command === 'open_side_panel') {
    openSidePanel();
  }
});

// Handle browser action click
chrome.action.onClicked.addListener((tab) => {
  console.log('Browser action clicked');
  openSidePanel(tab);
});

function openSidePanel(tabFromGesture = null) {
  const openForTab = (activeTab) => {
    if (!activeTab || !activeTab.id) return;

    const tabId = activeTab.id;
    const windowId = activeTab.windowId;

    // Configure side panel without awaiting to preserve user gesture context for open().
    chrome.sidePanel.setOptions({
      tabId,
      path: 'sidepanel.html',
      enabled: true
    }).catch((setOptionsError) => {
      console.warn('Failed to set tab side panel options:', setOptionsError);
    });

    chrome.sidePanel.open({ tabId }).then(() => {
      console.log('Side panel opened successfully for tab', tabId);
    }).catch((error) => {
      console.warn('Tab-scoped side panel open failed:', error);
      chrome.sidePanel.open({ windowId }).then(() => {
        console.log('Side panel opened successfully for window', windowId);
      }).catch((fallbackError) => {
        console.error('Failed to open side panel:', fallbackError);
      });
    });
  };

  if (tabFromGesture && tabFromGesture.id) {
    openForTab(tabFromGesture);
    return;
  }

  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    openForTab(tabs[0]);
  });
}

function isInjectableUrl(url) {
  if (!url) return false;
  const blockedPrefixes = [
    'chrome://',
    'chrome-extension://',
    'edge://',
    'about:',
    'view-source:'
  ];
  return !blockedPrefixes.some(prefix => url.startsWith(prefix));
}

async function ensureContentScriptReady(tab) {
  if (!tab || !tab.id) {
    return { success: false, error: 'No active tab' };
  }

  if (!isInjectableUrl(tab.url)) {
    return { success: false, error: 'Content script not available on this page' };
  }

  try {
    await chrome.tabs.sendMessage(tab.id, { action: 'PING' });
    return { success: true, available: true };
  } catch (pingError) {
    console.log('Initial content script ping failed, attempting injection:', pingError?.message || pingError);
  }

  try {
    await chrome.scripting.insertCSS({
      target: { tabId: tab.id },
      files: ['content.css']
    });
  } catch (cssError) {
    console.log('Content CSS injection skipped/failed:', cssError?.message || cssError);
  }

  try {
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ['content.js']
    });
  } catch (scriptError) {
    return {
      success: false,
      error: scriptError?.message || 'Failed to inject content script'
    };
  }

  try {
    await chrome.tabs.sendMessage(tab.id, { action: 'PING' });
    return { success: true, available: true };
  } catch (retryError) {
    return {
      success: false,
      error: retryError?.message || 'Content script not responding after injection'
    };
  }
}

async function getActiveTab() {
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs && tabs[0] ? tabs[0] : null;
}

async function getActiveTabContext() {
  const activeTab = await getActiveTab();
  let domain = 'Unknown Domain';
  try {
    domain = activeTab?.url ? new URL(activeTab.url).hostname : 'Unknown Domain';
  } catch (error) {
    console.warn('Failed to resolve active tab domain:', error);
  }

  const fallback = {
    tab: activeTab,
    accessToken: null,
    userEmail: 'extension_user',
    page_url: activeTab?.url || 'Unknown URL',
    page_name: activeTab?.title || 'Unknown Page',
    page_domain: domain
  };

  if (!activeTab || !activeTab.id || !isInjectableUrl(activeTab.url)) {
    return fallback;
  }

  try {
    const result = await chrome.scripting.executeScript({
      target: { tabId: activeTab.id },
      func: () => {
        const payload = {
          accessToken: null,
          userEmail: null,
          page_url: window.location.href,
          page_name: document.title || window.location.pathname || 'Unknown Page',
          page_domain: window.location.hostname || 'Unknown Domain'
        };

        try {
          const sessionRaw = window.localStorage.getItem('qfast_session');
          if (sessionRaw) {
            const session = JSON.parse(sessionRaw);
            payload.accessToken = session?.access_token || null;
            payload.userEmail = session?.user?.email || null;
            return payload;
          }
        } catch (error) {
          console.warn('Failed to parse qfast_session:', error);
        }

        try {
          const legacyRaw = window.localStorage.getItem('qfast_user');
          if (legacyRaw) {
            const legacy = JSON.parse(legacyRaw);
            payload.userEmail = legacy?.email || null;
          }
        } catch (error) {
          console.warn('Failed to parse qfast_user:', error);
        }

        return payload;
      }
    });

    const payload = result && result[0] ? result[0].result : null;
    return {
      tab: activeTab,
      accessToken: payload?.accessToken || null,
      userEmail: (payload?.userEmail || fallback.userEmail).toString().trim() || 'extension_user',
      page_url: payload?.page_url || fallback.page_url,
      page_name: payload?.page_name || fallback.page_name,
      page_domain: payload?.page_domain || fallback.page_domain
    };
  } catch (error) {
    console.warn('Failed to read active tab context:', error);
    return fallback;
  }
}

async function buildApiRequestOptions(method, body = null) {
  const context = await getActiveTabContext();
  const headers = {
    'Content-Type': 'application/json'
  };

  if (context.accessToken) {
    headers.Authorization = `Bearer ${context.accessToken}`;
  }

  return {
    context,
    options: {
      method,
      headers,
      ...(body ? { body: JSON.stringify(body) } : {})
    }
  };
}

async function fetchStoredXpaths(sessionId = null) {
  const effectiveSessionId = sessionId || panelState.lastSavedSessionId || null;
  const { context, options } = await buildApiRequestOptions('GET');
  const apiUrl = await getApiUrl(
    effectiveSessionId
      ? `/api/extension-xpaths?session_id=${encodeURIComponent(effectiveSessionId)}`
      : '/api/extension-xpaths'
  );

  const response = await fetch(apiUrl, options);
  if (!response.ok) {
    const errorText = await response.text();
    throw new Error(`HTTP ${response.status}: ${errorText}`);
  }

  const result = await response.json();
  const xpaths = Array.isArray(result?.xpaths) ? result.xpaths : [];
  panelState.selectedXPaths = xpaths;
  panelState.lastSavedSessionId = effectiveSessionId;
  await persistPanelState();

  return {
    success: true,
    xpaths,
    session_id: effectiveSessionId,
    user_email: result?.user_email || context.userEmail
  };
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  console.log('Background received:', request.action);

  try {
    // State management
    if (request.type === 'saveState') {
      panelState = { ...panelState, ...request.data };
      console.log('Panel state saved:', panelState);
      void persistPanelState();
      if (sendResponse) sendResponse({ success: true, panelState: panelState });
      return;
    }

    if (request.type === 'getState') {
      console.log('Panel state retrieved:', panelState);
      if (sendResponse) sendResponse(panelState);
      return;
    }

    // PING_CONTENT_SCRIPT
    if (request.action === 'PING_CONTENT_SCRIPT') {
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        if (tabs[0] && tabs[0].id) {
          console.log('Pinging content script on tab:', tabs[0].id, 'URL:', tabs[0].url);
          const result = await ensureContentScriptReady(tabs[0]);
          if (!result.success) {
            console.error('Content script ping failed:', result.error);
            if (sendResponse) sendResponse({ success: false, available: false, error: result.error });
            return;
          }
          console.log('Content script ping successful');
          if (sendResponse) sendResponse({ success: true, available: true });
        } else {
          if (sendResponse) sendResponse({ success: false, available: false, error: 'No active tab' });
        }
      });
      return true;
    }

    // START_CAPTURE
    if (request.action === 'START_CAPTURE') {
      panelState.captureMode = true;
      void persistPanelState();
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        if (tabs[0] && tabs[0].id) {
          console.log('Sending START_CAPTURE to tab:', tabs[0].url);
          const ready = await ensureContentScriptReady(tabs[0]);
          if (!ready.success) {
            console.error('Failed to prepare content script:', ready.error);
            if (sendResponse) sendResponse({ success: false, error: ready.error });
            return;
          }

          chrome.tabs.sendMessage(tabs[0].id, { action: 'START_CAPTURE' })
            .then(() => {
              console.log('START_CAPTURE sent successfully to tab', tabs[0].id, 'URL:', tabs[0].url);
              if (sendResponse) sendResponse({ success: true });
            })
            .catch(err => {
              console.error('Failed to send START_CAPTURE to tab', tabs[0].id, 'URL:', tabs[0].url, 'Error:', err);
              console.log('Content script not available. Please reload the page or the extension.');
              if (sendResponse) sendResponse({
                success: false,
                error: 'Content script not loaded. Please reload the page and try again.'
              });
            });
        } else {
          console.log('No active tab found');
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
        }
      });
      return true;
    }

    // STOP_CAPTURE
    if (request.action === 'STOP_CAPTURE') {
      panelState.captureMode = false;
      void persistPanelState();
      chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        if (tabs[0] && tabs[0].id) {
          console.log('Sending STOP_CAPTURE to tab:', tabs[0].url);
          chrome.tabs.sendMessage(tabs[0].id, { action: 'STOP_CAPTURE' })
            .then(() => {
              console.log('STOP_CAPTURE sent successfully');
              if (sendResponse) sendResponse({ success: true });
            })
            .catch(err => {
              console.error('Failed to send STOP_CAPTURE:', err);
              if (sendResponse) sendResponse({ success: false, error: err.message });
            });
        } else {
          console.log('No active tab found for STOP_CAPTURE');
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
        }
      });
      return true;
    }

    // ELEMENT_CAPTURED - forward to side panel
    if (request.action === 'ELEMENT_CAPTURED') {
      console.log('Element captured, forwarding to side panel');

      // Send to side panel via runtime message
      chrome.runtime.sendMessage({
        action: 'ELEMENT_CAPTURED',
        xpathData: request.xpathData
      }).catch(err => {
        console.log('Side panel not available:', err);
      });

      if (sendResponse) sendResponse({ success: true });
      return;
    }


    // GET_CAPTURE_STATUS
    if (request.action === 'GET_CAPTURE_STATUS') {
      if (sendResponse) sendResponse({ active: panelState.captureMode });
      return;
    }

    // CAPTURE_MODE_CHANGED
    if (request.action === 'CAPTURE_MODE_CHANGED') {
      panelState.captureMode = request.active || false;
      void persistPanelState();
      if (sendResponse) sendResponse({ success: true });
      return;
    }

    // SAVE_XPATHS_TO_BACKEND
    if (request.action === 'SAVE_XPATHS_TO_BACKEND') {
      console.log('Saving XPaths to backend API:', request.xpaths);
      const requestedSessionId = request.session_id || panelState.lastSavedSessionId || `sidepanel_session_${Date.now()}`;

      (async () => {
        try {
          const { context, options } = await buildApiRequestOptions('POST', null);
          const userEmail = (request.user_email || request.userEmail || context.userEmail || 'extension_user').toString().trim() || 'extension_user';
          const enrichedXpaths = (request.xpaths || []).map(xpath => ({
            ...xpath,
            element_name: xpath.element_name || xpath.elementName || xpath.object_name || 'Captured Element',
            elementName: xpath.elementName || xpath.element_name || xpath.object_name || 'Captured Element',
            object_name: xpath.object_name || xpath.element_name || xpath.elementName || 'Captured Element',
            page_name: xpath.page_name || context.page_name || 'Unknown Page',
            page_url: xpath.page_url || context.page_url || 'Unknown URL',
            page_domain: xpath.page_domain || context.page_domain || 'Unknown Domain'
          }));

          const requestData = {
            xpaths: enrichedXpaths,
            session_id: requestedSessionId,
            user_email: userEmail
          };
          const apiUrl = await getApiUrl('/api/extension-xpaths');
          const response = await fetch(apiUrl, {
            ...options,
            body: JSON.stringify(requestData)
          });

          console.log('API Response status:', response.status);
          if (response.ok) {
            const result = await response.json();
            console.log('XPaths saved successfully:', result);
            panelState.selectedXPaths = Array.isArray(result?.stored_xpaths) && result.stored_xpaths.length
              ? result.stored_xpaths
              : enrichedXpaths;
            panelState.lastSavedSessionId = result?.session_id || requestedSessionId;
            await persistPanelState();
            if (sendResponse) {
              sendResponse({
                success: true,
                session_id: panelState.lastSavedSessionId,
                stored_xpaths: panelState.selectedXPaths
              });
            }
            return;
          }

          const errorText = await response.text();
          console.error('Failed to save XPaths:', response.status, errorText);
          if (sendResponse) sendResponse({ success: false, error: `HTTP ${response.status}: ${errorText}` });
        } catch (error) {
          console.error('Error saving XPaths:', error);
          if (sendResponse) sendResponse({ success: false, error: error.message });
        }
      })();

      return true; // Keep message channel open for async response
    }

    if (request.action === 'LOAD_XPATHS_FROM_BACKEND') {
      (async () => {
        try {
          const result = await fetchStoredXpaths(request.session_id || null);
          if (sendResponse) sendResponse(result);
        } catch (error) {
          console.error('Failed to load XPaths from backend:', error);
          if (sendResponse) sendResponse({ success: false, error: error.message });
        }
      })();
      return true;
    }

    // BULK_VALIDATE_SELECTORS
    if (request.action === 'BULK_VALIDATE_SELECTORS') {
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        const tab = tabs && tabs[0];
        if (!tab || !tab.id) {
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
          return;
        }

        const ready = await ensureContentScriptReady(tab);
        if (!ready.success) {
          if (sendResponse) sendResponse({ success: false, error: ready.error });
          return;
        }

        chrome.tabs.sendMessage(tab.id, {
          action: 'BULK_VALIDATE_SELECTORS',
          items: request.items || []
        }).then((response) => {
          if (sendResponse) sendResponse(response || { success: false, error: 'No response from content script' });
        }).catch((error) => {
          if (sendResponse) sendResponse({ success: false, error: error.message });
        });
      });
      return true;
    }

    // START_DOM_WATCHER
    if (request.action === 'START_DOM_WATCHER') {
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        const tab = tabs && tabs[0];
        if (!tab || !tab.id) {
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
          return;
        }

        const ready = await ensureContentScriptReady(tab);
        if (!ready.success) {
          if (sendResponse) sendResponse({ success: false, error: ready.error });
          return;
        }

        chrome.tabs.sendMessage(tab.id, {
          action: 'START_DOM_WATCHER',
          items: request.items || []
        }).then((response) => {
          if (sendResponse) sendResponse(response || { success: true });
        }).catch((error) => {
          if (sendResponse) sendResponse({ success: false, error: error.message });
        });
      });
      return true;
    }

    // STOP_DOM_WATCHER
    if (request.action === 'STOP_DOM_WATCHER') {
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        const tab = tabs && tabs[0];
        if (!tab || !tab.id) {
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
          return;
        }

        const ready = await ensureContentScriptReady(tab);
        if (!ready.success) {
          if (sendResponse) sendResponse({ success: false, error: ready.error });
          return;
        }

        chrome.tabs.sendMessage(tab.id, { action: 'STOP_DOM_WATCHER' })
          .then((response) => {
            if (sendResponse) sendResponse(response || { success: true });
          })
          .catch((error) => {
            if (sendResponse) sendResponse({ success: false, error: error.message });
          });
      });
      return true;
    }

    // SCRAPE_PATTERNS
    if (request.action === 'SCRAPE_PATTERNS') {
      chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
        const tab = tabs && tabs[0];
        if (!tab || !tab.id) {
          if (sendResponse) sendResponse({ success: false, error: 'No active tab' });
          return;
        }

        const ready = await ensureContentScriptReady(tab);
        if (!ready.success) {
          if (sendResponse) sendResponse({ success: false, error: ready.error });
          return;
        }

        chrome.tabs.sendMessage(tab.id, { action: 'SCRAPE_PATTERNS' })
          .then((response) => {
            if (sendResponse) sendResponse(response || { success: false, error: 'No response from content script' });
          })
          .catch((error) => {
            if (sendResponse) sendResponse({ success: false, error: error.message });
          });
      });
      return true;
    }

    // DOM_WATCH_ALERT - forward to sidepanel
    if (request.action === 'DOM_WATCH_ALERT') {
      chrome.runtime.sendMessage({
        action: 'DOM_WATCH_ALERT',
        payload: request.payload
      }).catch(() => {
        // side panel may not be open
      });

      if (sendResponse) sendResponse({ success: true });
      return;
    }

  } catch (error) {
    console.error('Error handling message:', error);
    if (sendResponse) sendResponse({ success: false, error: error.message });
  }
});

console.log('QA-talyst Extension Background Script: Loaded successfully');
