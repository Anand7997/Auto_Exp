/**
 * Thin shim that keeps the legacy `useToast()` / `toast({...})` API
 * but delegates to Sonner under the hood.
 *
 * This lets existing call sites keep working without any changes.
 * The Radix <Toaster> has been removed from App.tsx.
 */
import { toast as sonnerToast } from 'sonner';

interface ToastOptions {
  title?: string;
  description?: string;
  variant?: 'default' | 'destructive';
  duration?: number;
}

function toast(options: ToastOptions) {
  const msg = String(options.title ?? '');
  const desc = options.description ? String(options.description) : undefined;
  const opts = { description: desc, duration: options.duration };

  if (options.variant === 'destructive') {
    sonnerToast.error(msg, opts);
  } else {
    sonnerToast(msg, opts);
  }
}

export function useToast() {
  return { toast };
}

export { toast };
