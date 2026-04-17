import { useTheme } from 'next-themes';
import { Sun, Moon, Monitor } from 'lucide-react';
import { cn } from '@/lib/utils';

export function ThemeToggle({ collapsed = false }: { collapsed?: boolean }) {
  const { theme, setTheme } = useTheme();

  if (collapsed) {
    return (
      <button
        onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
        className="w-9 h-9 rounded-lg flex items-center justify-center hover:bg-secondary/60 transition-colors"
        title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
      >
        {theme === 'dark' ? (
          <Sun className="w-4 h-4 text-amber-500" />
        ) : (
          <Moon className="w-4 h-4 text-indigo-500" />
        )}
      </button>
    );
  }

  return (
    <div className="flex items-center bg-secondary/50 rounded-lg p-1 gap-0.5">
      <button
        onClick={() => setTheme('light')}
        className={cn(
          "flex items-center justify-center rounded-md px-2.5 py-1.5 text-xs font-medium transition-all duration-200",
          theme === 'light'
            ? "bg-white dark:bg-white text-amber-600 shadow-sm"
            : "text-muted-foreground hover:text-foreground"
        )}
        title="Light mode"
      >
        <Sun className="w-3.5 h-3.5 mr-1" />
        Light
      </button>
      <button
        onClick={() => setTheme('dark')}
        className={cn(
          "flex items-center justify-center rounded-md px-2.5 py-1.5 text-xs font-medium transition-all duration-200",
          theme === 'dark'
            ? "bg-slate-700 text-indigo-300 shadow-sm"
            : "text-muted-foreground hover:text-foreground"
        )}
        title="Dark mode"
      >
        <Moon className="w-3.5 h-3.5 mr-1" />
        Dark
      </button>
      <button
        onClick={() => setTheme('system')}
        className={cn(
          "flex items-center justify-center rounded-md px-2.5 py-1.5 text-xs font-medium transition-all duration-200",
          theme === 'system'
            ? "bg-white dark:bg-slate-700 text-foreground shadow-sm"
            : "text-muted-foreground hover:text-foreground"
        )}
        title="System theme"
      >
        <Monitor className="w-3.5 h-3.5 mr-1" />
        Auto
      </button>
    </div>
  );
}
