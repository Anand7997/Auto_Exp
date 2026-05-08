import React, { useState, useEffect, useRef } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Globe, Copy, Clipboard, RefreshCw, CheckCircle, AlertCircle, Download } from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { buildApiUrl } from '@/config/api';
import { getAccessToken, getRefreshToken, getStoredUserEmail } from '@/auth/session';

interface MapExtensionControllerProps {
  onXPathAdd: (xpath: string) => void;
  isExtensionConnected: boolean;
  onConnectionChange: (connected: boolean) => void;
  onImplementXPaths?: (xpaths: Array<{element_name: string, xpath: string, page_name: string, page_url?: string}>) => void;
}

const MapExtensionController: React.FC<MapExtensionControllerProps> = ({
  onXPathAdd,
  isExtensionConnected,
  onConnectionChange,
  onImplementXPaths
}) => {

  const { toast } = useToast();
  
  const [showInstructions, setShowInstructions] = useState(false);
  const [lastDetectedXPath, setLastDetectedXPath] = useState('');
  const [connectionStatus, setConnectionStatus] = useState<'disconnected' | 'connecting' | 'connected'>('disconnected');
  const [currentSessionId, setCurrentSessionId] = useState<string>(() => {
    return `session_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
  });
  const heartbeatIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const getCurrentUserEmail = (): string => {
    return getStoredUserEmail() || 'extension_user';
  };

  const syncAuthSessionToExtension = () => {
    window.postMessage({
      type: 'QATALYST_SYNC_AUTH_SESSION',
      access_token: getAccessToken(),
      refresh_token: getRefreshToken(),
      user_email: getCurrentUserEmail(),
      timestamp: Date.now()
    }, '*');
  };

  const [storedXPaths, setStoredXPaths] = useState<Array<{id: number, element_name: string, xpath: string, page_name: string, page_url?: string, page_domain?: string, created_at: string, session_id: string, user_email?: string}>>([]);
  const [isStoringToDB, setIsStoringToDB] = useState(false);
  const [isResettingXPaths, setIsResettingXPaths] = useState(false);
  const [isRefreshingXPaths, setIsRefreshingXPaths] = useState(false);
  const [lastApiResponse, setLastApiResponse] = useState<any>(null);
  const [lastRefreshTime, setLastRefreshTime] = useState<number>(0);
  const REFRESH_CACHE_DURATION = 3000;

  const normalizeStoredXpaths = (items: any[]): Array<{
    id: number;
    element_name: string;
    xpath: string;
    page_name: string;
    page_url?: string;
    page_domain?: string;
    created_at: string;
    session_id: string;
    user_email?: string;
  }> => {
    return (items || [])
      .filter(Boolean)
      .map((item, index) => ({
        id: Number(item.id) || Date.now() + index,
        element_name: String(item.element_name || item.elementName || item.object_name || 'Captured Element'),
        xpath: String(item.xpath || ''),
        page_name: String(item.page_name || item.pageName || 'Unknown Page'),
        page_url: item.page_url || item.pageUrl || '',
        page_domain: item.page_domain || item.pageDomain || '',
        created_at: String(item.created_at || new Date().toISOString()),
        session_id: String(item.session_id || currentSessionId || ''),
        user_email: item.user_email || item.userEmail || getCurrentUserEmail()
      }))
      .filter((item) => item.element_name && item.xpath);
  };

  const storeXPathToDatabase = async (xpath: string, elementName: string = 'Captured Element', pageName: string = 'Unknown Page', showToast: boolean = true) => {
    try {
      setIsStoringToDB(true);
      console.log('💾 [DEBUG] storeXPathToDatabase called with:', { xpath, elementName, pageName, sessionId: currentSessionId });

      const apiUrl = buildApiUrl('/api/extension-xpaths');
      console.log('💾 [DEBUG] API URL:', apiUrl);
      const requestPayload = {
        xpath: xpath,
        element_name: elementName,
        page_name: pageName,
        created_by: getCurrentUserEmail(),
        session_id: currentSessionId
      };
      console.log('💾 [DEBUG] Request payload:', requestPayload);

      console.log('🌐 [DEBUG] Making fetch request to:', apiUrl);
      const response = await fetch(apiUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {}),
          'X-User-Email': getCurrentUserEmail()
        },
        body: JSON.stringify(requestPayload)
      });

      console.log('💾 [DEBUG] Response status:', response.status);
      console.log('💾 [DEBUG] Response ok:', response.ok);
      console.log('💾 [DEBUG] Response headers:', Object.fromEntries(response.headers.entries()));

      if (!response.ok) {
        let errorData;
        try {
          errorData = await response.json();
          console.log('💾 [DEBUG] Error response data:', errorData);
        } catch (e) {
          const errorText = await response.text();
          console.log('💾 [DEBUG] Error response text:', errorText);
          errorData = { error: errorText };
        }
        throw new Error(errorData.error || `HTTP ${response.status}: ${response.statusText}`);
      }

      const result = await response.json();
      console.log('✅ XPath stored to database successfully:', result);

      if (showToast) {
        toast({
          title: "✅ XPath Stored",
          description: "XPath stored in database successfully",
        });
      }

      return result;
    } catch (error: any) {
      console.error('❌ Error storing XPath to database:', error);
      if (showToast) {
        toast({
          title: "❌ Database Error",
          description: `Failed to store XPath: ${error.message}`,
          variant: "destructive"
        });
      }
      throw error;
    } finally {
      setIsStoringToDB(false);
    }
  };

  const loadStoredXPaths = async (forceRefresh = false) => {
    const loadingStartTime = performance.now();
    const currentTime = Date.now();
    
    try {
      console.log('⚡ ULTRA-FAST LOAD: Starting XPath refresh...');
      setIsRefreshingXPaths(true);
      
      if (!forceRefresh && lastApiResponse && (currentTime - lastRefreshTime) < REFRESH_CACHE_DURATION) {
        console.log('⚡ Using cached data (age:', (currentTime - lastRefreshTime) + 'ms)');
        setIsRefreshingXPaths(false);

        toast({
          title: "⚡ Instant Refresh",
          description: `Using cached data (${storedXPaths.length} XPaths)`,
          duration: 1500,
        });
        
        return storedXPaths;
      }
      
      const apiUrl = buildApiUrl('/api/extension-xpaths');
      console.log('🚀 Ultra-fast API call to:', apiUrl);

      const fetchForUser = async (userEmail: string) => {
        const controller = new AbortController();
        const timeoutId = setTimeout(() => controller.abort(), 5000);

        try {
          const response = await fetch(apiUrl, {
            signal: controller.signal,
            headers: {
              ...(getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {}),
              'X-User-Email': userEmail
            }
          });

          if (!response.ok) {
            const errorData = await response.json().catch(async () => ({ error: await response.text() }));
            console.error('❌ API returned error:', errorData);
            throw new Error(errorData.error || 'Failed to load XPaths from database');
          }

          return response.json();
        } finally {
          clearTimeout(timeoutId);
        }
      };

      const currentUserEmail = getCurrentUserEmail();
      let responseData = await fetchForUser(currentUserEmail);
      console.log('⚡ Ultra-fast response received:', responseData);
      
      let xpaths = [];
      
      if (Array.isArray(responseData)) {
        xpaths = responseData;
      } else if (responseData?.xpaths && Array.isArray(responseData.xpaths)) {
        xpaths = responseData.xpaths;
      }

      if (xpaths.length === 0 && currentUserEmail !== 'extension_user') {
        console.log('🔁 No rows for logged-in user, retrying with extension_user');
        responseData = await fetchForUser('extension_user');
        if (Array.isArray(responseData)) {
          xpaths = responseData;
        } else if (responseData?.xpaths && Array.isArray(responseData.xpaths)) {
          xpaths = responseData.xpaths;
        }
      }
      
      const normalizedXpaths = normalizeStoredXpaths(xpaths);

      if (normalizedXpaths.length > 0) {
        normalizedXpaths.sort((a: any, b: any) => {
          const timeA = new Date(a.created_at).getTime();
          const timeB = new Date(b.created_at).getTime();
          return timeA - timeB;
        });
      }
      
      setLastApiResponse(responseData);
      setLastRefreshTime(currentTime);
      setStoredXPaths(normalizedXpaths);

      const loadingTime = Math.round(performance.now() - loadingStartTime);
      console.log(`⚡ ULTRA-FAST LOAD COMPLETE: ${normalizedXpaths.length} XPaths loaded in ${loadingTime}ms`);
      
      if (loadingTime < 100) {
        toast({
          title: "⚡ Instant Refresh!",
          description: `Loaded ${normalizedXpaths.length} XPaths instantly`,
          duration: 1000,
        });
      } else {
        toast({
          title: "✅ Fast Refresh",
          description: `Loaded ${normalizedXpaths.length} XPaths in ${loadingTime}ms`,
          duration: 2000,
        });
      }
      
      return normalizedXpaths;
    } catch (error: any) {
      console.error('❌ Error loading XPaths:', error);
      setIsRefreshingXPaths(false);
      
      toast({
        title: "❌ Refresh Failed",
        description: `Error: ${error.message}. Showing previous data.`,
        variant: "destructive",
        duration: 3000,
      });
      
      return storedXPaths.length > 0 ? storedXPaths : [];
    } finally {
      setIsRefreshingXPaths(false);
    }
  };

  const deleteAllXPathsForSession = async (showToast: boolean = true) => {
    try {
      console.log('🗑️  Deleting all unimplemented XPaths from database');
      setIsResettingXPaths(true);
      setStoredXPaths([]);
      console.log('✅ Cleared storedXPaths state immediately');
      
      const response = await fetch(buildApiUrl('/api/extension-xpaths/clear'), {
        method: 'DELETE',
        headers: {
          'Content-Type': 'application/json',
          ...(getAccessToken() ? { Authorization: `Bearer ${getAccessToken()}` } : {}),
          'X-User-Email': getCurrentUserEmail()
        }
      });

      if (!response.ok) {
        const contentType = response.headers.get('content-type');
        if (contentType?.includes('application/json')) {
          const errorData = await response.json();
          throw new Error(errorData.error || `Failed to delete XPaths: ${response.status} ${response.statusText}`);
        } else {
          throw new Error(`Failed to delete XPaths: ${response.status} ${response.statusText}`);
        }
      }

      const result = await response.json();
      console.log('✅ All unimplemented XPaths deleted from database:', result);
      
      setLastApiResponse(null);
      setLastRefreshTime(0);
      
      if (showToast) {
        toast({
          title: "⚡ Instant Reset",
          description: "All XPaths deleted and panel cleared instantly",
        });
      }
      
      setTimeout(() => {
        setIsResettingXPaths(false);
        console.log('✅ Reset flag cleared, auto-refresh can resume');
      }, 1000);
      
      return result;
    } catch (error: any) {
      console.error('❌ Error deleting XPaths:', error);
      setIsResettingXPaths(false);
      
      if (showToast) {
        toast({
          title: "❌ Reset Failed",
          description: `Failed to reset: ${error.message}`,
          variant: "destructive"
        });
      }
      throw error;
    }
  };

  const handleMessage = (event: MessageEvent) => {
    console.log('🌐 [DEBUG] Window message received:', event.data);
    console.log('🌐 [DEBUG] Message type:', event.data?.type);
    console.log('🌐 [DEBUG] Connection status:', connectionStatus);
    console.log('🌐 [DEBUG] Current session ID:', currentSessionId);

    try {
      const isXPathMessage = event.data?.type === 'XPATH_CAPTURED_FROM_EXTENSION' ||
                            event.data?.type === 'XPATH_BATCH_CAPTURED_FROM_EXTENSION';

      if (isXPathMessage && connectionStatus === 'disconnected') {
        console.log('✅ [DEBUG] Extension message received - auto-connecting...');
        setConnectionStatus('connected');
        onConnectionChange(true);
      }

      if (event.data?.type === 'XPATH_CAPTURED_FROM_EXTENSION') {
        const { xpath, timestamp } = event.data;
        console.log('✅ [DEBUG] Received XPath from extension:', xpath, 'Time:', timestamp);

        if (xpath && typeof xpath === 'string' && xpath.trim().length > 0) {
          setLastDetectedXPath(xpath);

          storeXPathToDatabase(xpath, 'Captured Element from Extension', 'Extension Page', false)
            .then(() => loadStoredXPaths(true))
            .then(() => {
              window.dispatchEvent(new CustomEvent('xpath-captured-from-extension', {
                detail: { xpath: xpath, source: 'extension-single', timestamp: timestamp }
              }));

              console.log('🔄 Calling onXPathAdd with:', xpath);
              onXPathAdd(xpath);
              setConnectionStatus('connected');
              onConnectionChange(true);
            })
            .catch((error) => {
              console.error('❌ Error in XPath storage/loading process:', error);
              window.dispatchEvent(new CustomEvent('xpath-captured-from-extension', {
                detail: { xpath: xpath, source: 'extension-single', timestamp: timestamp }
              }));

              onXPathAdd(xpath);
              setConnectionStatus('connected');
              onConnectionChange(true);
            });
        }
      } else if (event.data?.type === 'XPATH_BATCH_SAVED_TO_DATABASE') {
        console.log('🎯 [DEBUG] RECEIVED XPATH_BATCH_SAVED_TO_DATABASE MESSAGE!');
        const savedXpaths = normalizeStoredXpaths(event.data.stored_xpaths || []);
        if (savedXpaths.length > 0) {
          setStoredXPaths(savedXpaths);
          setLastApiResponse({ xpaths: savedXpaths });
          setLastRefreshTime(Date.now());
          setConnectionStatus('connected');
          onConnectionChange(true);
        } else {
          loadStoredXPaths(true).catch((error) => {
            console.error('❌ Error loading XPaths from database:', error);
          });
        }

      } else if (event.data?.type === 'XPATH_BATCH_CAPTURED_FROM_EXTENSION') {
        console.log('🎯 [DEBUG] RECEIVED XPATH_BATCH_CAPTURED_FROM_EXTENSION MESSAGE!');
        const { xpaths } = event.data;

        if (xpaths && Array.isArray(xpaths) && xpaths.length > 0) {
          const storePromises = xpaths.map(async (xpathData: any, index: number) => {
            let xpath, elementName, pageName;
            if (typeof xpathData === 'string') {
              xpath = xpathData;
              elementName = event.data.elementNames && event.data.elementNames[index] ? event.data.elementNames[index] : `Captured Element ${index + 1}`;
              pageName = 'Extension Page';
            } else {
              xpath = xpathData.xpath;
              elementName = xpathData.elementName || `Captured Element ${index + 1}`;
              pageName = xpathData.pageName || 'Extension Page';
            }

            try {
              await storeXPathToDatabase(xpath, elementName, pageName);
              return { success: true, xpath, elementName, index };
            } catch (error) {
              console.error(`❌ Error storing XPath ${index + 1}:`, error);
              return { success: false, xpath, elementName, index, error };
            }
          });

          Promise.all(storePromises).then((results) => {
            const successful = results.filter(r => r.success);
            const failed = results.filter(r => !r.success);

            if (successful.length > 0) {
              loadStoredXPaths(true).then(() => {
                successful.forEach(({ xpath, index }) => {
                  window.dispatchEvent(new CustomEvent('xpath-captured-from-extension', {
                    detail: { xpath: xpath, source: 'extension-batch', index: index + 1, total: xpaths.length }
                  }));

                  onXPathAdd(xpath);
                });

                setConnectionStatus('connected');
                onConnectionChange(true);

                toast({
                  title: `✅ ${successful.length} XPaths Stored & Loaded`,
                  description: `Successfully stored and loaded ${successful.length} XPaths from database`,
                });
              });
            }

            if (failed.length > 0) {
              toast({
                title: `❌ ${failed.length} XPaths Failed`,
                description: `Failed to store ${failed.length} XPaths. Check console for details.`,
                variant: "destructive"
              });
            }
          });
        }
      } else if (event.data?.type === 'EXTENSION_STATUS') {
        console.log('📊 Extension status update:', event.data.status);
        if (event.data.status === 'connected') {
          setConnectionStatus('connected');
          onConnectionChange(true);
        }
      } else if (event.data?.type === 'TEST_MESSAGE') {
        console.log('🧪 Test message received:', event.data.message);
        toast({
          title: "🧪 Test Message",
          description: event.data.message,
        });
        setConnectionStatus('connected');
      }
    } catch (error) {
      console.error('❌ Error processing message:', error);
    }
  };

  useEffect(() => {
    syncAuthSessionToExtension();
    window.addEventListener('message', handleMessage);
    console.log('✅ MapExtensionController: Message listener added');
    
    return () => {
      window.removeEventListener('message', handleMessage);
      if (heartbeatIntervalRef.current) {
        clearInterval(heartbeatIntervalRef.current);
      }
      console.log('🗑️ MapExtensionController: Message listener removed');
    };
  }, []);

  useEffect(() => {
    if (storedXPaths.length > 0) {
      console.log('🗑️ Clearing cache due to new XPath data');
      setLastApiResponse(null);
      setLastRefreshTime(0);
    }
  }, [storedXPaths.length]);

  useEffect(() => {
    console.log('🧹 Clearing extension-related localStorage data on mount');
    
    try {
      const keysToClear = [
        'extension_captured_xpaths',
        'extensionXPathData',
        'smartXPath_selectedXPaths',
        'xpath_captured_from_extension',
        'test_steps_data',
        'testStepsCache',
        'tempXPaths'
      ];
      
      keysToClear.forEach(key => {
        const existing = localStorage.getItem(key);
        if (existing) {
          localStorage.removeItem(key);
        }
      });
      
      console.log('🧹 Extension localStorage data cleared');
    } catch (error) {
      console.log('⚠️ Error clearing localStorage:', error);
    }
  }, []);

  const connectToExtension = () => {
    console.log('🔗 User initiated extension connection...');
    
    if (connectionStatus === 'connected' || connectionStatus === 'connecting') {
      console.log('⚠️ Connection already in progress or completed');
      return;
    }
    
    const newSessionId = `session_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
    setCurrentSessionId(newSessionId);
    console.log('🎫 Generated new session ID:', newSessionId);
    setConnectionStatus('connecting');
    
    syncAuthSessionToExtension();
    window.postMessage({
      type: 'FRONTEND_READY_FOR_XPATH',
      session_id: newSessionId,
      timestamp: Date.now()
    }, '*');
    
    window.postMessage({
      type: 'CONNECT_FRONTEND',
      session_id: newSessionId,
      timestamp: Date.now()
    }, '*');
    
    toast({
      title: "🔄 Extension Connecting",
      description: "Extension connection initiated. Ready to receive XPaths.",
    });
    
    setShowInstructions(true);
    
    if (heartbeatIntervalRef.current) {
      clearInterval(heartbeatIntervalRef.current);
    }
    
    heartbeatIntervalRef.current = setInterval(() => {
      window.postMessage({
        type: 'PING',
        timestamp: Date.now()
      }, '*');
    }, 5000);
    
    setConnectionStatus('connected');
    onConnectionChange(true);
    
    toast({
      title: "✅ Extension Connected",
      description: "Ready to receive XPaths from the Chrome extension",
    });
  };

  const downloadExtension = () => {
    const downloadUrl = buildApiUrl('/api/extension/download');
    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = 'chrome-extension.zip';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);

    toast({
      title: "Extension Download Started",
      description: "Chrome extension package is being downloaded.",
    });
  };

  const getStatusIcon = () => {
    switch (connectionStatus) {
      case 'connected':
        return <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'connecting':
        return <RefreshCw className="w-4 h-4 text-yellow-500 animate-spin" />;
      default:
        return <AlertCircle className="w-4 h-4 text-red-500" />;
    }
  };

  const getStatusText = () => {
    switch (connectionStatus) {
      case 'connected':
        return 'Connected';
      case 'connecting':
        return 'Connecting...';
      default:
        return 'Disconnected';
    }
  };

  const handleImplementXPaths = async () => {
    if (!storedXPaths || storedXPaths.length === 0) {
      toast({
        title: "⚠️ No XPaths to Implement",
        description: "Please capture and store XPaths first",
        variant: "destructive"
      });
      return;
    }

    console.log('🔧 Implementing XPaths to test steps:', storedXPaths);
    
    const xpathsToImplement = storedXPaths.map(xp => ({
      element_name: xp.element_name,
      xpath: xp.xpath,
      page_name: xp.page_name,
      page_url: xp.page_url
    }));

    if (onImplementXPaths) {
      try {
        onImplementXPaths(xpathsToImplement);
        console.log('🗑️ Auto-deleting XPaths after successful implementation...');
        await deleteAllXPathsForSession(false);
        
        toast({
          title: "✅ XPaths Implemented & Deleted",
          description: `Implemented ${xpathsToImplement.length} XPath(s) to test steps. Database has been cleared.`,
        });
      } catch (error: any) {
        console.error('❌ Error during implementation process:', error);
        toast({
          title: "⚠️ Partial Success",
          description: `XPaths implemented but deletion failed: ${error.message}`,
          variant: "destructive"
        });
      }
    } else {
      toast({
        title: "⚠️ Implementation Not Configured",
        description: "onImplementXPaths callback not configured",
        variant: "destructive"
      });
    }
  };

  const getXPathConfidence = (xpath: string): { level: 'high' | 'medium' | 'low'; label: string; style: string } => {
    if (!xpath) return { level: 'low', label: 'No XPath', style: 'bg-red-100 text-red-700' };
    if (/data-testid|data-cy|data-qa|aria-label/i.test(xpath))
      return { level: 'high', label: 'High Confidence', style: 'bg-green-100 text-green-700' };
    if (/\[@id=|@name=/.test(xpath))
      return { level: 'high', label: 'High Confidence', style: 'bg-green-100 text-green-700' };
    if (/\[@class=/.test(xpath) || /text\(/.test(xpath))
      return { level: 'medium', label: 'Medium', style: 'bg-yellow-100 text-yellow-700' };
    return { level: 'low', label: 'Low — may be brittle', style: 'bg-red-100 text-red-700' };
  };

  const getXPathType = (xpath: string): string => {
    if (/data-testid/i.test(xpath)) return 'data-testid';
    if (/data-cy|data-qa/i.test(xpath)) return 'data-*';
    if (/aria-label/i.test(xpath)) return 'aria';
    if (/\[@id=/.test(xpath)) return 'id';
    if (/\[@name=/.test(xpath)) return 'name';
    if (/\[@class=/.test(xpath)) return 'class';
    if (/text\(/.test(xpath)) return 'text';
    return 'xpath-complex';
  };

  return (
    <Card className="bg-gradient-to-r from-blue-50 to-blue-100 border-blue-200">
      <CardHeader className="pb-3">
        <CardTitle className="text-lg text-blue-800 flex items-center">
          <Globe className="w-5 h-5 mr-2" />
          Map Extension Controller
          {(isExtensionConnected || connectionStatus === 'connected') && (
            <span className="ml-2 px-2 py-1 bg-green-100 text-green-700 text-xs rounded-full">
              Connected
            </span>
          )}
          {isStoringToDB && (
            <span className="ml-2 px-2 py-1 bg-yellow-100 text-yellow-700 text-xs rounded-full flex items-center">
              <RefreshCw className="w-3 h-3 mr-1 animate-spin" />
              Storing to DB
            </span>
          )}
          {isRefreshingXPaths && (
            <span className="ml-2 px-2 py-1 bg-blue-100 text-blue-700 text-xs rounded-full flex items-center">
              <RefreshCw className="w-3 h-3 mr-1 animate-spin" />
              Fast Refresh
            </span>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {!(isExtensionConnected || connectionStatus === 'connected') ? (
          <div className="text-center">
            <p className="text-sm text-blue-600 mb-4">
              Click to set up extension communication
            </p>
            <Button
              onClick={connectToExtension}
              className="bg-blue-600 hover:bg-blue-700"
            >
              <Globe className="w-4 h-4 mr-2" />
              Connect Extension
            </Button>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="p-4 bg-white border border-gray-200 rounded-lg">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-gray-700 flex items-center">
                  {getStatusIcon()}
                  <span className="ml-2">Connection Status: {getStatusText()}</span>
                </h4>
              </div>
            </div>

            {storedXPaths.length > 0 ? (
              <div className="space-y-4">
                <div className="p-6 bg-gradient-to-r from-green-50 to-emerald-50 border-2 border-green-300 rounded-lg">
                  <h4 className="text-lg font-bold text-green-800 mb-4 flex items-center">
                    <CheckCircle className="w-6 h-6 mr-2 text-green-600" />
                    ✅ Captured XPaths ({storedXPaths.length} stored in database)
                  </h4>
                  
                  {/* Bulk accept high-confidence button */}
                  {storedXPaths.some(x => getXPathConfidence(x.xpath).level === 'high') && (
                    <div className="mb-3 flex items-center justify-between rounded-lg bg-green-50 border border-green-200 px-3 py-2">
                      <span className="text-xs text-green-700 font-medium">
                        {storedXPaths.filter(x => getXPathConfidence(x.xpath).level === 'high').length} high-confidence XPaths ready
                      </span>
                      <Button
                        size="sm"
                        className="bg-green-600 text-white hover:bg-green-700 text-xs gap-1"
                        onClick={() => {
                          const highConf = storedXPaths.filter(x => getXPathConfidence(x.xpath).level === 'high');
                          if (onImplementXPaths) {
                            onImplementXPaths(highConf.map(x => ({ element_name: x.element_name, xpath: x.xpath, page_name: x.page_name, page_url: x.page_url })));
                            toast({ title: `${highConf.length} high-confidence XPaths accepted` });
                          }
                        }}
                      >
                        <CheckCircle className="w-3.5 h-3.5" />
                        Accept All High Confidence
                      </Button>
                    </div>
                  )}

                  <div className="space-y-3 max-h-64 overflow-y-auto">
                    {storedXPaths.map((xpathData, index) => {
                      const conf = getXPathConfidence(xpathData.xpath);
                      const xtype = getXPathType(xpathData.xpath);
                      return (
                        <div key={xpathData.id} className={`p-3 bg-white border-2 rounded-lg hover:shadow-md transition-shadow ${conf.level === 'high' ? 'border-green-200' : conf.level === 'medium' ? 'border-yellow-200' : 'border-red-200'}`}>
                          <div className="flex items-start justify-between mb-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <div className="w-7 h-7 bg-primary rounded-full flex items-center justify-center text-primary-foreground font-bold text-xs shrink-0">
                                {index + 1}
                              </div>
                              <div className="min-w-0">
                                <div className="font-semibold text-foreground text-sm truncate">{xpathData.element_name}</div>
                                <div className="text-xs text-muted-foreground truncate">
                                  {xpathData.page_name}
                                </div>
                              </div>
                            </div>
                            <div className="flex items-center gap-1 shrink-0 ml-2">
                              <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${conf.style}`}>{conf.label}</span>
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-secondary text-muted-foreground">{xtype}</span>
                              <Button size="sm" variant="outline" onClick={() => navigator.clipboard.writeText(xpathData.xpath)} className="h-6 w-6 p-0">
                                <Copy className="w-3 h-3" />
                              </Button>
                            </div>
                          </div>
                          <div className="bg-muted/40 p-2 rounded-md border border-border/30">
                            <code className="text-xs font-mono text-foreground break-all leading-relaxed">{xpathData.xpath}</code>
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  <div className="mt-4 pt-4 border-t-2 border-green-300 space-y-3">
                    <Button
                      onClick={handleImplementXPaths}
                      className="w-full bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 text-white font-bold py-4 rounded-lg shadow-lg"
                      size="lg"
                    >
                      <Globe className="w-5 h-5 mr-2" />
                      Implement All XPaths to Test Steps
                    </Button>
                    <p className="text-xs text-muted-foreground text-center">
                      Auto-populates test steps with {storedXPaths.length} captured XPath(s) in order
                    </p>
                  </div>
                </div>

                <div className="flex gap-2">
                  <Button
                    onClick={() => loadStoredXPaths(true)}
                    variant="outline"
                    size="sm"
                    className="flex-1 border-blue-300 text-blue-600"
                    disabled={isRefreshingXPaths}
                  >
                    <RefreshCw className={`w-4 h-4 mr-2 ${isRefreshingXPaths ? 'animate-spin' : ''}`} />
                    {isRefreshingXPaths ? 'Fast Refresh...' : 'Fast Refresh'}
                  </Button>
                  <Button
                    onClick={() => deleteAllXPathsForSession()}
                    variant="destructive"
                    size="sm"
                    className="flex-1"
                    disabled={isResettingXPaths}
                  >
                    <RefreshCw className={`w-4 h-4 mr-2 ${isResettingXPaths ? 'animate-spin' : ''}`} />
                    {isResettingXPaths ? 'Resetting...' : 'Reset'}
                  </Button>
                </div>
              </div>
            ) : (
              <div className="p-6 bg-gradient-to-r from-blue-50 to-indigo-50 border-2 border-dashed border-blue-300 rounded-lg text-center">
                <Globe className="w-16 h-16 mx-auto mb-4 text-blue-400 opacity-50" />
                <h4 className="text-lg font-bold text-blue-800 mb-2">🎯 Ready to Capture XPaths</h4>
                <p className="text-sm text-blue-700 mb-4">
                  Use the Chrome extension to capture elements from any website. They will appear here automatically!
                </p>
                <ol className="text-xs text-blue-600 space-y-1 list-decimal list-inside text-left inline-block">
                  <li>Click extension icon</li>
                  <li>Click "Start Capture"</li>
                  <li>Click elements to capture</li>
                  <li>Click "Add to TestSteps"</li>
                  <li>XPaths will appear here ✅</li>
                </ol>
              </div>
            )}

            {showInstructions && (
              <div className="p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
                <h5 className="font-semibold text-yellow-800 mb-2">📖 How to use:</h5>
                <ol className="text-xs text-yellow-700 space-y-1 list-decimal list-inside">
                  <li>Navigate to any website</li>
                  <li>Click the Chrome extension icon</li>
                  <li>Click "Start Capture" button</li>
                  <li>Click elements you want to automate (3+)</li>
                  <li>Click "Add to TestSteps" button</li>
                  <li>XPaths will appear in this panel 🎉</li>
                  <li>Click "🚀 Implement" to add them to Test Steps Grid</li>
                </ol>
              </div>
            )}
          </div>
        )}
        
        <div className="mt-4 pt-4 border-t border-gray-200">
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={downloadExtension}
              size="sm"
              variant="outline"
            >
              <Download className="w-4 h-4 mr-2" />
              Download Extension
            </Button>
            
            {connectionStatus === 'connected' && (
              <>
                <Button
                  onClick={() => deleteAllXPathsForSession()}
                  size="sm"
                  variant="destructive"
                  disabled={isResettingXPaths}
                >
                  <RefreshCw className={`w-4 h-4 mr-2 ${isResettingXPaths ? 'animate-spin' : ''}`} />
                  {isResettingXPaths ? 'Resetting...' : 'Reset'}
                </Button>
                
                <Button
                  onClick={() => loadStoredXPaths(true)}
                  size="sm"
                  variant="outline"
                  disabled={isRefreshingXPaths || isStoringToDB}
                >
                  <RefreshCw className={`w-4 h-4 mr-2 ${isRefreshingXPaths ? 'animate-spin' : ''}`} />
                  {isRefreshingXPaths ? 'Fast Refresh...' : 'Fast Refresh'}
                </Button>
              </>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
};

export default MapExtensionController;
