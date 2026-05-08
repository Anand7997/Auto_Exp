import { useState, useCallback, useRef } from 'react';
import { buildApiUrl } from '@/config/api';
import { getAccessToken } from '@/auth/session';

interface StreamOptions {
  system_prompt: string;
  user_prompt: string;
  max_tokens?: number;
  temperature?: number;
  selected_model?: string;
}

interface UseAIStreamReturn {
  streamText: string;
  isStreaming: boolean;
  error: string | null;
  startStream: (options: StreamOptions) => Promise<string>;
  reset: () => void;
}

export function useAIStream(): UseAIStreamReturn {
  const [streamText, setStreamText] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const reset = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
    setStreamText('');
    setIsStreaming(false);
    setError(null);
  }, []);

  const startStream = useCallback(async (options: StreamOptions): Promise<string> => {
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    setStreamText('');
    setIsStreaming(true);
    setError(null);

    const token = getAccessToken();
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    let fullText = '';

    try {
      const response = await fetch(buildApiUrl('/api/ai/stream-generate'), {
        method: 'POST',
        headers,
        body: JSON.stringify(options),
        signal: controller.signal,
      });

      if (!response.ok) {
        const body = await response.text();
        throw new Error(`Stream request failed: ${response.status} ${body}`);
      }

      const reader = response.body!.getReader();
      const decoder = new TextDecoder();

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        const lines = chunk.split('\n');

        for (const line of lines) {
          if (!line.startsWith('data:')) continue;
          const raw = line.slice(5).trim();
          if (raw === '[DONE]') break;

          let event: { text?: string; error?: string };
          try {
            event = JSON.parse(raw) as { text?: string; error?: string };
          } catch {
            // skip malformed SSE lines
            continue;
          }
          if (event.error) {
            throw new Error(event.error);
          }
          if (event.text) {
            fullText += event.text;
            setStreamText((prev) => prev + event.text!);
          }
        }
      }
    } catch (err: any) {
      if (err.name !== 'AbortError') {
        const msg = err.message ?? 'Streaming failed';
        setError(msg);
        throw new Error(msg);
      }
    } finally {
      setIsStreaming(false);
    }

    return fullText;
  }, []);

  return { streamText, isStreaming, error, startStream, reset };
}
