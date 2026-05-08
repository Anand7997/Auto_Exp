import React from 'react';
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from '@/components/ui/command';
import {
  BarChart3,
  Code,
  FileSearch,
  Home,
  Play,
  Settings,
  Shield,
  Sparkles,
  Target,
  type LucideIcon,
} from 'lucide-react';

interface NavItem {
  id: string;
  label: string;
  icon: LucideIcon;
  keywords: string;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'Home', label: 'Home', icon: Home, keywords: 'home dashboard' },
  { id: 'auth', label: 'Access Control & Authorization', icon: Shield, keywords: 'auth users permissions authorize admin' },
  { id: 'requirements', label: 'Requirements & Feasibility', icon: FileSearch, keywords: 'requirements brd analysis feasibility document upload' },
  { id: 'planning', label: 'Automation Planning', icon: Target, keywords: 'planning projects modules test cases' },
  { id: 'development', label: 'Automation Development', icon: Code, keywords: 'development test steps page objects locators xpath' },
  { id: 'artificial-intelligence', label: 'Artificial Intelligence', icon: Sparkles, keywords: 'ai generate workflow debug analysis healing' },
  { id: 'execution', label: 'Test Lab', icon: Play, keywords: 'execution test lab run execute selenium playwright cypress' },
  { id: 'reporting', label: 'Reporting & Analytics', icon: BarChart3, keywords: 'reporting allure results coverage analytics history' },
  { id: 'maintenance', label: 'Maintenance', icon: Settings, keywords: 'maintenance health system cleanup diagnostics security' },
];

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onNavigate: (tabId: string) => void;
}

const CommandPalette: React.FC<CommandPaletteProps> = ({ open, onOpenChange, onNavigate }) => {
  const handleSelect = (id: string) => {
    onNavigate(id);
    onOpenChange(false);
  };

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput placeholder="Go to section... type to filter" />
      <CommandList>
        <CommandEmpty>No matching section found.</CommandEmpty>
        <CommandGroup heading="Navigate to">
          {NAV_ITEMS.map((item) => (
            <CommandItem
              key={item.id}
              value={`${item.label} ${item.keywords}`}
              onSelect={() => handleSelect(item.id)}
              className="gap-3 cursor-pointer"
            >
              <item.icon className="h-4 w-4 text-muted-foreground shrink-0" />
              <span>{item.label}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      </CommandList>
      <div className="flex items-center justify-end border-t px-3 py-2">
        <span className="text-xs text-muted-foreground">
          Press <CommandShortcut>Esc</CommandShortcut> to close
        </span>
      </div>
    </CommandDialog>
  );
};

export default CommandPalette;
