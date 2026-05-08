import React from 'react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Separator } from '@/components/ui/separator';
import { Keyboard } from 'lucide-react';

interface ShortcutRow {
  keys: string[];
  description: string;
}

interface ShortcutGroup {
  title: string;
  shortcuts: ShortcutRow[];
}

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: 'Navigation',
    shortcuts: [
      { keys: ['Ctrl', 'K'], description: 'Open command palette' },
      { keys: ['Shift', '?'], description: 'Show keyboard shortcuts' },
      { keys: ['B'], description: 'Toggle sidebar' },
      { keys: ['Esc'], description: 'Close dialog / go back' },
    ],
  },
  {
    title: 'Sections',
    shortcuts: [
      { keys: ['Ctrl', 'K'], description: 'then type "Planning" to jump there' },
      { keys: ['Ctrl', 'K'], description: 'then type "AI" to jump to AI section' },
      { keys: ['Ctrl', 'K'], description: 'then type "Test Lab" to run tests' },
    ],
  },
  {
    title: 'Theme',
    shortcuts: [
      { keys: ['Click'], description: 'Sun/Moon icon to toggle dark mode' },
    ],
  },
];

function Key({ label }: { label: string }) {
  return (
    <kbd className="inline-flex items-center justify-center rounded border border-border bg-muted px-2 py-0.5 text-[11px] font-mono font-medium text-muted-foreground shadow-sm min-w-[24px]">
      {label}
    </kbd>
  );
}

interface KeyboardShortcutsPanelProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const KeyboardShortcutsPanel: React.FC<KeyboardShortcutsPanelProps> = ({ open, onOpenChange }) => {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Keyboard className="h-5 w-5 text-primary" />
            Keyboard Shortcuts
          </DialogTitle>
        </DialogHeader>

        <div className="space-y-5 mt-2">
          {SHORTCUT_GROUPS.map((group, gi) => (
            <div key={gi}>
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-3">
                {group.title}
              </p>
              <div className="space-y-2">
                {group.shortcuts.map((row, si) => (
                  <div key={si} className="flex items-center justify-between gap-4">
                    <span className="text-sm text-foreground">{row.description}</span>
                    <div className="flex items-center gap-1 shrink-0">
                      {row.keys.map((k, ki) => (
                        <React.Fragment key={ki}>
                          <Key label={k} />
                          {ki < row.keys.length - 1 && (
                            <span className="text-muted-foreground text-xs">+</span>
                          )}
                        </React.Fragment>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              {gi < SHORTCUT_GROUPS.length - 1 && <Separator className="mt-4" />}
            </div>
          ))}
        </div>

        <p className="text-xs text-muted-foreground text-center pt-2 border-t border-border mt-2">
          Press <Key label="Shift" /> + <Key label="?" /> anytime to show this panel
        </p>
      </DialogContent>
    </Dialog>
  );
};

export default KeyboardShortcutsPanel;
