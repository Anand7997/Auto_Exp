import React, { useState, useEffect, useCallback } from 'react';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { buildApiUrl } from '@/config/api';
import { cn } from '@/lib/utils';

interface HealthData {
  database: boolean;
  backend: boolean;
  ai_provider: boolean;
}

type Status = 'ok' | 'warn' | 'error' | 'loading';

function getOverallStatus(data: HealthData | null, error: boolean): Status {
  if (error) return 'error';
  if (!data) return 'loading';
  if (!data.database) return 'error';
  if (!data.ai_provider) return 'warn';
  return 'ok';
}

const STATUS_STYLES: Record<Status, { dot: string; ping: string; label: string; text: string }> = {
  ok:      { dot: 'bg-green-500',  ping: 'bg-green-400',  label: 'All systems operational', text: 'text-green-600 dark:text-green-400' },
  warn:    { dot: 'bg-yellow-500', ping: 'bg-yellow-400', label: 'Some services degraded',  text: 'text-yellow-600 dark:text-yellow-400' },
  error:   { dot: 'bg-red-500',    ping: 'bg-red-400',    label: 'Service disruption',       text: 'text-red-600 dark:text-red-400' },
  loading: { dot: 'bg-gray-400',   ping: 'bg-gray-300',   label: 'Checking…',                text: 'text-muted-foreground' },
};

const StatusIndicator: React.FC = () => {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [fetchError, setFetchError] = useState(false);

  const check = useCallback(async () => {
    try {
      const res = await fetch(buildApiUrl('/api/health'));
      if (!res.ok) throw new Error();
      const data: HealthData = await res.json();
      setHealth(data);
      setFetchError(false);
    } catch {
      setFetchError(true);
    }
  }, []);

  useEffect(() => {
    void check();
    const id = setInterval(() => void check(), 60_000);
    return () => clearInterval(id);
  }, [check]);

  const status = getOverallStatus(health, fetchError);
  const { dot, ping, label, text } = STATUS_STYLES[status];

  const tooltip = health
    ? [
        `Database: ${health.database ? '✓ Connected' : '✗ Unreachable'}`,
        `Backend: ✓ Running`,
        `AI Provider: ${health.ai_provider ? '✓ Ready' : '✗ Not configured'}`,
      ].join('\n')
    : label;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div className="glass-card px-3 py-1.5 rounded-lg hidden lg:flex items-center gap-2 text-xs text-muted-foreground cursor-default select-none">
          <span className="font-medium">System</span>
          <span className="relative flex h-2 w-2">
            <span className={cn('animate-ping absolute inline-flex h-full w-full rounded-full opacity-60', ping)} />
            <span className={cn('relative inline-flex rounded-full h-2 w-2', dot)} />
          </span>
          <span className={cn('font-medium', text)}>{label}</span>
        </div>
      </TooltipTrigger>
      <TooltipContent side="bottom" className="whitespace-pre-line text-xs">
        {tooltip}
      </TooltipContent>
    </Tooltip>
  );
};

export default StatusIndicator;
