import React, { useEffect, useState } from 'react';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { AlertTriangle, Settings, ShieldCheck, UserCheck, ChevronRight, ArrowLeft, Shield } from 'lucide-react';
import { useAuth } from '@/auth/useAuth';
import { getStoredUser } from '@/auth/session';
import AuthorizeUsers from './AuthorizeUsers';
import AuthorizeFunctions from './AuthorizeFunctions';
import OwnershipAssignmentPanel from './OwnershipAssignmentPanel';
import { motion } from '@/components/ui/motion';

interface CurrentUser {
  id: number;
  username: string;
  email: string;
  role?: string;
  last_login?: string | null;
}

export type AuthDashboardPage =
  | 'blocks'
  | 'authorize-users'
  | 'authorize-functions'
  | 'assigning-tests';

interface AuthDashboardProps {
  onBack?: () => void;
  onFunctionSelect?: (func: any) => void;
  initialPage?: AuthDashboardPage;
}

const AuthDashboard: React.FC<AuthDashboardProps> = ({
  onFunctionSelect,
  initialPage = 'blocks',
}) => {
  const [currentPage, setCurrentPage] = useState<AuthDashboardPage>(initialPage);
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const { user: authUser, hasPermission } = useAuth();

  const isAdmin = authUser?.role === 'Admin';
  const canManageUsers = isAdmin || hasPermission('admin_users');
  const canManagePermissions = isAdmin || hasPermission('admin_permissions');
  const canAccessAuth = canManageUsers || canManagePermissions;

  useEffect(() => {
    setCurrentPage(initialPage);
  }, [initialPage]);

  useEffect(() => {
    const parsedUser = getStoredUser();
    if (parsedUser) {
      setCurrentUser(parsedUser);
    }
  }, []);

  if (!canAccessAuth) {
    return (
      <div className="min-h-[60vh] flex items-center justify-center">
        <motion.div
          className="text-center max-w-sm"
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ type: 'spring', stiffness: 200, damping: 20 }}
        >
          <div className="w-14 h-14 rounded-2xl bg-red-500/10 flex items-center justify-center mx-auto mb-4">
            <AlertTriangle className="w-7 h-7 text-red-500" />
          </div>
          <h2 className="text-xl font-bold text-foreground mb-2">Access Denied</h2>
          <p className="text-muted-foreground text-sm">You are not allowed to access AUTH.</p>
        </motion.div>
      </div>
    );
  }

  const authCards = [
    { key: 'authorize-users' as AuthDashboardPage, icon: UserCheck, bg: 'bg-blue-600', label: 'Authorize Users', desc: 'Approve users and manage their roles', show: canManageUsers },
    { key: 'authorize-functions' as AuthDashboardPage, icon: Settings, bg: 'bg-indigo-600', label: 'Authorize Functions', desc: 'Control access to platform functions', show: canManagePermissions },
    { key: 'assigning-tests' as AuthDashboardPage, icon: ShieldCheck, bg: 'bg-emerald-600', label: 'Assigning Tests', desc: 'Assign legacy projects, modules, and test cases', show: canManagePermissions },
  ];

  return (
    <div className="min-h-screen">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {/* Header */}
        <motion.div
          className="page-header"
          initial={{ opacity: 0, y: -12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ type: 'spring', stiffness: 120, damping: 14 }}
        >
          <div className="flex items-center gap-3 mb-1">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-600 to-purple-600 flex items-center justify-center shadow-md">
              <Shield className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="text-2xl font-bold text-foreground">AUTH Dashboard</h2>
              <p className="text-muted-foreground text-sm">Manage user access, function permissions, and ownership controls</p>
            </div>
          </div>
        </motion.div>

        <div className="surface-section overflow-hidden">
          {currentPage === 'blocks' && (
            <motion.div
              className="p-6 sm:p-8"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ type: 'spring', stiffness: 120, damping: 16 }}
            >
              <p className="text-muted-foreground text-sm mb-6">Choose an authorization or ownership task</p>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {authCards.filter(c => c.show).map((card) => {
                  const Icon = card.icon;
                  return (
                    <Card
                      key={card.key}
                      className="group surface-interactive cursor-pointer"
                      onClick={() => setCurrentPage(card.key)}
                    >
                      <CardContent className="p-5">
                        <div className="flex items-start gap-4">
                          <div className={`w-10 h-10 rounded-xl ${card.bg} flex items-center justify-center shadow-sm flex-shrink-0 group-hover:scale-105 transition-transform`}>
                            <Icon className="w-5 h-5 text-white" />
                          </div>
                          <div className="flex-1 min-w-0">
                            <h3 className="text-sm font-semibold text-foreground mb-1">{card.label}</h3>
                            <p className="text-xs text-muted-foreground leading-relaxed">{card.desc}</p>
                          </div>
                          <ChevronRight className="w-4 h-4 text-muted-foreground/30 group-hover:text-muted-foreground/60 group-hover:translate-x-0.5 transition-all flex-shrink-0 mt-1" />
                        </div>
                      </CardContent>
                    </Card>
                  );
                })}
              </div>
            </motion.div>
          )}

          {currentPage === 'authorize-users' && canManageUsers && (
            <div>
              <div className="px-5 py-3 border-b border-border/40 flex items-center">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm gap-1.5">
                  <ArrowLeft className="w-4 h-4" />
                  Back to AUTH
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                {currentUser ? (
                  <AuthorizeUsers currentUser={currentUser} />
                ) : (
                  <div className="empty-state">
                    <p className="text-muted-foreground">Loading user information...</p>
                  </div>
                )}
              </div>
            </div>
          )}

          {currentPage === 'authorize-functions' && canManagePermissions && (
            <div>
              <div className="px-5 py-3 border-b border-border/40 flex items-center">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm gap-1.5">
                  <ArrowLeft className="w-4 h-4" />
                  Back to AUTH
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <AuthorizeFunctions onFunctionSelect={onFunctionSelect} />
              </div>
            </div>
          )}

          {currentPage === 'assigning-tests' && canManagePermissions && (
            <div>
              <div className="px-5 py-3 border-b border-border/40 flex items-center">
                <Button variant="ghost" size="sm" onClick={() => setCurrentPage('blocks')} className="rounded-lg text-sm gap-1.5">
                  <ArrowLeft className="w-4 h-4" />
                  Back to AUTH
                </Button>
              </div>
              <div className="p-5 sm:p-6">
                <OwnershipAssignmentPanel />
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default AuthDashboard;
