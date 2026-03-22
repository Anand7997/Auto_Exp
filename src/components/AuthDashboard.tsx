import React, { useEffect, useState } from 'react';
import { Card, CardContent } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { AlertTriangle, Settings, ShieldCheck, UserCheck } from 'lucide-react';
import { useAuth } from '@/auth/useAuth';
import { getStoredUser } from '@/auth/session';
import AuthorizeUsers from './AuthorizeUsers';
import AuthorizeFunctions from './AuthorizeFunctions';
import OwnershipAssignmentPanel from './OwnershipAssignmentPanel';

interface CurrentUser {
  id: number;
  username: string;
  email: string;
  role?: string;
  last_login: string;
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
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <AlertTriangle className="w-12 h-12 text-red-500 mx-auto mb-4" />
          <h2 className="text-2xl font-bold text-gray-900 mb-2">Access Denied</h2>
          <p className="text-gray-600">You are not allowed to access AUTH.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <div className="mb-8">
          <h2 className="text-2xl font-bold text-gray-900 mb-2">AUTH Dashboard</h2>
          <p className="text-gray-600 mb-8">
            Manage user access, function permissions, and legacy ownership assignments
          </p>
        </div>

        <div className="bg-white shadow rounded-lg">
          {currentPage === 'blocks' && (
            <div className="p-8">
              <h2 className="text-2xl font-bold text-gray-900 mb-6">AUTH</h2>
              <p className="text-gray-600 mb-8">Choose an authorization or ownership task</p>
              <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-3">
                {canManageUsers && (
                  <Card
                    className="cursor-pointer hover:shadow-lg transition-shadow"
                    onClick={() => setCurrentPage('authorize-users')}
                  >
                    <CardContent className="p-6">
                      <div className="flex items-center space-x-4">
                        <UserCheck className="w-8 h-8 text-blue-600" />
                        <div>
                          <h3 className="text-lg font-semibold">Authorize Users</h3>
                          <p className="text-gray-600">Approve users and manage their roles</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                )}
                {canManagePermissions && (
                  <Card
                    className="cursor-pointer hover:shadow-lg transition-shadow"
                    onClick={() => setCurrentPage('authorize-functions')}
                  >
                    <CardContent className="p-6">
                      <div className="flex items-center space-x-4">
                        <Settings className="w-8 h-8 text-indigo-600" />
                        <div>
                          <h3 className="text-lg font-semibold">Authorize Functions</h3>
                          <p className="text-gray-600">Control access to platform functions</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                )}
                {canManagePermissions && (
                  <Card
                    className="cursor-pointer hover:shadow-lg transition-shadow"
                    onClick={() => setCurrentPage('assigning-tests')}
                  >
                    <CardContent className="p-6">
                      <div className="flex items-center space-x-4">
                        <ShieldCheck className="w-8 h-8 text-emerald-600" />
                        <div>
                          <h3 className="text-lg font-semibold">Assigning Tests</h3>
                          <p className="text-gray-600">Assign legacy projects, modules, and test cases</p>
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                )}
              </div>
            </div>
          )}

          {currentPage === 'authorize-users' && canManageUsers && (
            <div>
              <div className="p-4 border-b border-gray-200">
                <Button variant="ghost" onClick={() => setCurrentPage('blocks')} className="mb-2">
                  Back to AUTH
                </Button>
              </div>
              <div className="p-6">
                {currentUser ? (
                  <AuthorizeUsers currentUser={currentUser} />
                ) : (
                  <div className="text-center py-8">
                    <p className="text-gray-500">Loading user information...</p>
                  </div>
                )}
              </div>
            </div>
          )}

          {currentPage === 'authorize-functions' && canManagePermissions && (
            <div>
              <div className="p-4 border-b border-gray-200">
                <Button variant="ghost" onClick={() => setCurrentPage('blocks')} className="mb-2">
                  Back to AUTH
                </Button>
              </div>
              <div className="p-6">
                <AuthorizeFunctions onFunctionSelect={onFunctionSelect} />
              </div>
            </div>
          )}

          {currentPage === 'assigning-tests' && canManagePermissions && (
            <div>
              <div className="p-4 border-b border-gray-200">
                <Button variant="ghost" onClick={() => setCurrentPage('blocks')} className="mb-2">
                  Back to AUTH
                </Button>
              </div>
              <div className="p-6">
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
