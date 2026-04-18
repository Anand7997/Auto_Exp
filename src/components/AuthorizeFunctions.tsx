import React, { useState, useEffect } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { buildApiUrl } from '../config/api';
import { ChevronRight, Info, Users, AlertCircle } from 'lucide-react';

interface Function {
  id: string;
  name: string;
  description: string;
  icon: string;
  color: string;
}

interface Assignment {
  id: number;
  user_email: string;
  username: string;
  role: string;
  assigned_on: string;
}

interface AuthorizeFunctionsProps {
  onFunctionSelect?: (func: Function) => void;
}

const AuthorizeFunctions: React.FC<AuthorizeFunctionsProps> = ({ onFunctionSelect }) => {
  const [functions, setFunctions] = useState<Function[]>([]);
  const [assignments, setAssignments] = useState<{[key: string]: Assignment[]}>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchData();
  }, []);

  const fetchData = async () => {
    try {
      setLoading(true);
      const functionsData = await fetchFunctions();
      // Load assignments for all functions
      if (functionsData) {
        await Promise.all(functionsData.map((func: Function) => fetchAssignments(func.id)));
      }
      setError(null);
    } catch (err: any) {
      setError('Failed to fetch data');
    } finally {
      setLoading(false);
    }
  };

  const fetchFunctions = async (): Promise<Function[]> => {
    const response = await fetch(buildApiUrl('/api/functions'));
    const result = await response.json();
    if (response.ok) {
      setFunctions(result.functions);
      return result.functions;
    }
    return [];
  };

  const fetchAssignments = async (functionName: string) => {
    const response = await fetch(buildApiUrl(`/api/function-assignments/${functionName}`));
    const result = await response.json();
    if (response.ok) {
      setAssignments(prev => ({
        ...prev,
        [functionName]: result.assignments
      }));
    }
  };

  const getFunctionAssignments = (functionName: string) => {
    return assignments[functionName] || [];
  };

  const handleFunctionClick = (func: Function) => {
    if (onFunctionSelect) {
      onFunctionSelect(func);
    }
  };

  if (loading) {
    return (
      <div className="flex justify-center items-center h-64">
        <div className="relative">
          <div className="animate-spin rounded-full h-10 w-10 border-2 border-transparent border-t-primary border-r-primary/40"></div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="page-header">
        <h1 className="text-2xl font-bold text-foreground">Function Authorization</h1>
        <p className="text-muted-foreground text-sm">Click on function blocks to manage user assignments</p>
      </div>

      {error && (
        <div className="rounded-xl border border-red-500/20 bg-red-500/5 p-4 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0 mt-0.5" />
          <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
        </div>
      )}

      {/* Functions Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {functions.map((func) => (
          <Card
            key={func.id}
            className="group surface-interactive cursor-pointer"
            onClick={() => handleFunctionClick(func)}
          >
            <CardContent className="p-5">
              <div className="flex items-start gap-4">
                <div className={`flex-shrink-0 h-10 w-10 rounded-xl ${func.color} flex items-center justify-center shadow-sm group-hover:scale-105 transition-transform`}>
                  <span className="text-white font-bold text-sm">{func.icon.charAt(0)}</span>
                </div>
                <div className="flex-1 min-w-0">
                  <h3 className="text-sm font-semibold text-foreground mb-0.5">{func.name}</h3>
                  <p className="text-xs text-muted-foreground leading-relaxed">{func.description}</p>
                </div>
                <ChevronRight className="w-4 h-4 text-muted-foreground/30 group-hover:text-muted-foreground/60 group-hover:translate-x-0.5 transition-all flex-shrink-0 mt-1" />
              </div>
              <div className="mt-4 pt-3 border-t border-border/30">
                <div className="flex items-center gap-2">
                  <Users className="w-3.5 h-3.5 text-muted-foreground/50" />
                  <span className="text-xs font-medium text-muted-foreground">
                    {getFunctionAssignments(func.id).length} Users Assigned
                  </span>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="rounded-xl border border-blue-500/15 bg-blue-500/5 p-4 flex items-start gap-3">
        <Info className="w-5 h-5 text-blue-500 flex-shrink-0 mt-0.5" />
        <div>
          <h3 className="text-sm font-medium text-foreground">How to use</h3>
          <p className="text-sm text-muted-foreground mt-1">
            Click on any function block to navigate to the user management page.
            There you can assign and remove users from the selected function.
          </p>
        </div>
      </div>
    </div>
  );
};

export default AuthorizeFunctions;