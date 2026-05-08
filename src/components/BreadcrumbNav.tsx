import React from 'react';
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb';
import { Home } from 'lucide-react';

export interface BreadcrumbSegment {
  label: string;
  onClick?: () => void;
}

interface BreadcrumbNavProps {
  segments: BreadcrumbSegment[];
}

const BreadcrumbNav: React.FC<BreadcrumbNavProps> = ({ segments }) => {
  if (!segments.length) return null;

  return (
    <Breadcrumb>
      <BreadcrumbList>
        <BreadcrumbItem>
          <BreadcrumbLink
            onClick={segments[0]?.onClick}
            className="flex items-center gap-1 cursor-pointer text-muted-foreground hover:text-foreground transition-colors"
          >
            <Home className="h-3.5 w-3.5" />
            <span className="sr-only">Home</span>
          </BreadcrumbLink>
        </BreadcrumbItem>

        {segments.map((seg, i) => {
          const isLast = i === segments.length - 1;
          return (
            <React.Fragment key={i}>
              <BreadcrumbSeparator />
              <BreadcrumbItem>
                {isLast || !seg.onClick ? (
                  <BreadcrumbPage className="font-medium text-foreground max-w-[180px] truncate">
                    {seg.label}
                  </BreadcrumbPage>
                ) : (
                  <BreadcrumbLink
                    onClick={seg.onClick}
                    className="cursor-pointer text-muted-foreground hover:text-foreground transition-colors max-w-[140px] truncate"
                  >
                    {seg.label}
                  </BreadcrumbLink>
                )}
              </BreadcrumbItem>
            </React.Fragment>
          );
        })}
      </BreadcrumbList>
    </Breadcrumb>
  );
};

export default BreadcrumbNav;
