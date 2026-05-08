import React, { useState, useEffect } from 'react';
import { buildApiUrl } from '../config/api';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog';
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from '@/components/ui/alert-dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Plus, Edit, Trash2, UserCheck, UserX, Save, Users, AlertCircle, Loader2 } from 'lucide-react';
import { Checkbox } from '@/components/ui/checkbox';
import { useToast } from '@/hooks/use-toast';

interface User {
  id: number;
  username: string;
  email: string;
  status: string;
  role: string | null;
  created_at: string | null;
  last_login: string | null;
}

interface CurrentUser {
  id: number;
  username: string;
  email: string;
  role?: string;
  last_login?: string | null;
}

interface AuthorizeUsersProps {
  currentUser: CurrentUser;
}

const AuthorizeUsers: React.FC<AuthorizeUsersProps> = ({ currentUser }) => {
   const [users, setUsers] = useState<User[]>([]);
   const [loading, setLoading] = useState(true);
   const [error, setError] = useState<string | null>(null);
   const [processingUser, setProcessingUser] = useState<number | null>(null);
   const [showRoleModal, setShowRoleModal] = useState(false);
   const [selectedUserForApproval, setSelectedUserForApproval] = useState<User | null>(null);
   const [selectedRole, setSelectedRole] = useState<'User' | 'Admin'>('User');
   const [checkedIds, setCheckedIds] = useState<Set<number>>(new Set());
   const [bulkApproving, setBulkApproving] = useState(false);

   // CRUD state
   const [showCreateModal, setShowCreateModal] = useState(false);
   const [showEditModal, setShowEditModal] = useState(false);
   const [editingUser, setEditingUser] = useState<User | null>(null);
   const [newUser, setNewUser] = useState({
     username: '',
     email: '',
     role: 'User' as 'User' | 'Admin',
     status: 'Approved' as 'Pending' | 'Approved' | 'Rejected'
   });
   const [editUser, setEditUser] = useState({
     username: '',
     email: '',
     role: 'User' as 'User' | 'Admin',
     status: 'Approved' as 'Pending' | 'Approved' | 'Rejected'
   });

  useEffect(() => {
    fetchUsers();
  }, []);

  const fetchUsers = async () => {
    try {
      setLoading(true);
      const response = await fetch(buildApiUrl('/api/users'), {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json',
        },
      });
      const result = await response.json();
      if (response.ok) {
        setUsers(result.users);
        setError(null);
      } else {
        setError(result.error || 'Failed to fetch users');
      }
    } catch (err: any) {
      setError('Network error. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const openRoleModal = (user: User) => {
    setSelectedUserForApproval(user);
    setSelectedRole('User'); // Default to User
    setShowRoleModal(true);
  };

  const closeRoleModal = () => {
    setShowRoleModal(false);
    setSelectedUserForApproval(null);
    setSelectedRole('User');
  };

  const handleBulkApprove = async () => {
    const ids = [...checkedIds];
    if (!ids.length) return;
    setBulkApproving(true);
    try {
      await Promise.all(ids.map(id =>
        fetch(buildApiUrl('/api/users/approve'), {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ user_id: id, role: 'User' }),
        })
      ));
      setCheckedIds(new Set());
      await fetchUsers();
    } catch {
      setError('Failed to bulk approve. Please try again.');
    } finally {
      setBulkApproving(false);
    }
  };

  const handleInlineRoleChange = async (userId: number, newRole: 'User' | 'Admin') => {
    try {
      await fetch(buildApiUrl(`/api/users/${userId}`), {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: newRole }),
      });
      setUsers(prev => prev.map(u => u.id === userId ? { ...u, role: newRole } : u));
    } catch {
      setError('Failed to update role.');
    }
  };

  const handleApproveUser = async () => {
    if (!selectedUserForApproval) return;

    try {
      setProcessingUser(selectedUserForApproval.id);
      const response = await fetch(buildApiUrl('/api/users/approve'), {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ user_id: selectedUserForApproval.id, role: selectedRole }),
      });
      const result = await response.json();
      if (response.ok) {
        await fetchUsers(); // Refresh the list
        closeRoleModal();
      } else {
        setError(result.error || 'Failed to approve user');
      }
    } catch (err: any) {
      setError('Network error. Please try again.');
    } finally {
      setProcessingUser(null);
    }
  };

  const handleRejectUser = async (userId: number) => {
     try {
       setProcessingUser(userId);
       const response = await fetch(buildApiUrl('/api/users/reject'), {
         method: 'PUT',
         headers: {
           'Content-Type': 'application/json',
         },
         body: JSON.stringify({ user_id: userId }),
       });
       const result = await response.json();
       if (response.ok) {
         await fetchUsers(); // Refresh the list
       } else {
         setError(result.error || 'Failed to reject user');
       }
     } catch (err: any) {
       setError('Network error. Please try again.');
     } finally {
       setProcessingUser(null);
     }
   };

  // CRUD Operations
  const handleCreateUser = async () => {
    if (!newUser.username.trim() || !newUser.email.trim()) {
      setError('Username and email are required');
      return;
    }

    try {
      setProcessingUser(-1); // Use -1 to indicate creating
      const response = await fetch(buildApiUrl('/api/users'), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(newUser),
      });
      const result = await response.json();
      if (response.ok) {
        await fetchUsers(); // Refresh the list
        setShowCreateModal(false);
        setNewUser({ username: '', email: '', role: 'User', status: 'Approved' });
        setError(null);
      } else {
        setError(result.error || 'Failed to create user');
      }
    } catch (err: any) {
      setError('Network error. Please try again.');
    } finally {
      setProcessingUser(null);
    }
  };

  const handleEditUser = (user: User) => {
    setEditingUser(user);
    setEditUser({
      username: user.username,
      email: user.email,
      role: (user.role as 'User' | 'Admin') || 'User',
      status: (user.status as 'Pending' | 'Approved' | 'Rejected') || 'Approved'
    });
    setShowEditModal(true);
  };

  const handleUpdateUser = async () => {
    if (!editingUser || !editUser.username.trim() || !editUser.email.trim()) {
      setError('Username and email are required');
      return;
    }

    try {
      setProcessingUser(editingUser.id);
      const response = await fetch(buildApiUrl(`/api/users/${editingUser.id}`), {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(editUser),
      });
      const result = await response.json();
      if (response.ok) {
        await fetchUsers(); // Refresh the list
        setShowEditModal(false);
        setEditingUser(null);
        setError(null);
      } else {
        setError(result.error || 'Failed to update user');
      }
    } catch (err: any) {
      setError('Network error. Please try again.');
    } finally {
      setProcessingUser(null);
    }
  };

  const handleDeleteUser = async (userId: number) => {
    if (!confirm('Are you sure you want to delete this user? This action cannot be undone.')) {
      return;
    }

    try {
      setProcessingUser(userId);
      const response = await fetch(buildApiUrl(`/api/users/${userId}`), {
        method: 'DELETE',
        headers: {
          'Content-Type': 'application/json',
        },
      });
      const result = await response.json();
      if (response.ok) {
        await fetchUsers(); // Refresh the list
        setError(null);
      } else {
        setError(result.error || 'Failed to delete user');
      }
    } catch (err: any) {
      setError('Network error. Please try again.');
    } finally {
      setProcessingUser(null);
    }
  };

  const getStatusBadge = (status: string) => {
    const statusClasses = {
      'Pending': 'bg-yellow-100 text-yellow-800',
      'Approved': 'bg-green-100 text-green-800',
      'Rejected': 'bg-red-100 text-red-800'
    };
    return statusClasses[status as keyof typeof statusClasses] || 'bg-gray-100 text-gray-800';
  };

  const getRoleBadge = (role: string | null) => {
    if (!role) return null;
    const roleClasses = {
      'Admin': 'bg-purple-100 text-purple-800',
      'User': 'bg-blue-100 text-blue-800'
    };
    return roleClasses[role as keyof typeof roleClasses] || 'bg-gray-100 text-gray-800';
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
    <div className="max-w-7xl mx-auto">
      <div className="page-header">
        <h1 className="text-2xl font-bold text-foreground">User Authorization</h1>
        <p className="text-muted-foreground text-sm">Manage user approvals and role assignments</p>
      </div>

      {error && (
        <div className="mb-6 rounded-xl border border-red-500/20 bg-red-500/5 p-4 flex items-start gap-3">
          <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0 mt-0.5" />
          <p className="text-sm text-red-600 dark:text-red-400">{error}</p>
        </div>
      )}

      <div className="surface-section overflow-hidden">
        <div className="px-5 py-4 border-b border-border/40">
          <div className="flex justify-between items-center gap-3 flex-wrap">
            <div>
              <h3 className="text-base font-semibold text-foreground">All Users</h3>
              <p className="text-sm text-muted-foreground mt-0.5">Review and manage user access</p>
            </div>
            <div className="flex items-center gap-2">
              {checkedIds.size > 0 && (
                <Button
                  size="sm"
                  onClick={handleBulkApprove}
                  disabled={bulkApproving}
                  className="btn-action-success gap-1.5"
                >
                  {bulkApproving
                    ? <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    : <UserCheck className="w-3.5 h-3.5" />}
                  Approve Selected ({checkedIds.size})
                </Button>
              )}
              <Button onClick={() => setShowCreateModal(true)} className="btn-action-primary">
                <Plus className="w-4 h-4" />
                Add User
              </Button>
            </div>
          </div>
        </div>

        <ul className="divide-y divide-border/30">
          {users.map((user) => (
            <li key={user.id} className="px-5 py-4 hover:bg-muted/20 transition-colors">
              <div className="flex items-center justify-between gap-4">
                <div className="flex items-center gap-3 flex-1 min-w-0">
                  {user.status === 'Pending' && (
                    <Checkbox
                      checked={checkedIds.has(user.id)}
                      onCheckedChange={(checked) => {
                        setCheckedIds(prev => {
                          const next = new Set(prev);
                          checked ? next.add(user.id) : next.delete(user.id);
                          return next;
                        });
                      }}
                    />
                  )}
                  <div className="flex items-center min-w-0">
                    <div className="flex-shrink-0">
                      <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-primary/20 to-primary/5 border border-primary/10 flex items-center justify-center">
                        <span className="text-sm font-semibold text-primary">
                          {user.username.charAt(0).toUpperCase()}
                        </span>
                      </div>
                    </div>
                    <div className="ml-3 min-w-0">
                      <div className="text-sm font-semibold text-foreground">{user.username}</div>
                      <div className="text-xs text-muted-foreground truncate">{user.email}</div>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <div className="flex flex-col items-end gap-1">
                    <span className={`${
                      user.status === 'Approved' ? 'badge-success' :
                      user.status === 'Pending' ? 'badge-warning' : 'badge-danger'
                    }`}>
                      {user.status}
                    </span>
                    {user.status === 'Approved' && (
                      <Select
                        value={user.role ?? 'User'}
                        onValueChange={(val) => handleInlineRoleChange(user.id, val as 'User' | 'Admin')}
                      >
                        <SelectTrigger className="h-6 text-xs border-border/40 bg-transparent px-2 w-20">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="User">User</SelectItem>
                          <SelectItem value="Admin">Admin</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  </div>

                  <div className="flex gap-1.5">
                    {user.status === 'Pending' && (
                      <>
                        <button
                          onClick={() => openRoleModal(user)}
                          disabled={processingUser === user.id}
                          className="btn-action-success"
                        >
                          {processingUser === user.id ? 'Processing...' : 'Approve'}
                        </button>
                        <button
                          onClick={() => handleRejectUser(user.id)}
                          disabled={processingUser === user.id}
                          className="btn-action-danger"
                        >
                          {processingUser === user.id ? 'Processing...' : 'Reject'}
                        </button>
                      </>
                    )}
                    <button
                      onClick={() => handleEditUser(user)}
                      disabled={processingUser === user.id}
                      className="btn-action-ghost"
                    >
                      <Edit className="w-3.5 h-3.5" />
                      Edit
                    </button>
                    <button
                      onClick={() => handleDeleteUser(user.id)}
                      disabled={processingUser === user.id}
                      className="btn-action-ghost text-red-500 hover:text-red-600 hover:bg-red-500/10 hover:border-red-500/20"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      Delete
                    </button>
                  </div>
                </div>
              </div>

              <div className="mt-2 text-xs text-muted-foreground">
                <div className="flex gap-4 tabular-nums">
                  <span>Created: {user.created_at ? new Date(user.created_at).toLocaleDateString() : 'N/A'}</span>
                  {user.last_login && (
                    <span>Last Login: {new Date(user.last_login).toLocaleDateString()}</span>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>

        {users.length === 0 && (
          <div className="empty-state">
            <Users className="w-12 h-12" />
            <h3>No users found</h3>
            <p>No users have registered yet.</p>
          </div>
        )}
      </div>

      {/* Role Selection Modal */}
      {showRoleModal && selectedUserForApproval && (
        <div className="fixed inset-0 bg-black/50 backdrop-blur-sm overflow-y-auto h-full w-full z-50 flex items-start justify-center pt-20">
          <div className="relative w-full max-w-sm mx-4 surface-section shadow-2xl p-6">
            <h3 className="text-base font-semibold text-foreground mb-4">
              Approve User: {selectedUserForApproval.username}
            </h3>
            <div className="mb-5">
              <label className="block text-sm font-medium text-foreground/80 mb-2">
                Select Role
              </label>
              <div className="space-y-2">
                <label className="flex items-center gap-2.5 p-3 rounded-xl border border-border/60 cursor-pointer hover:bg-secondary/30 transition-colors">
                  <input
                    type="radio"
                    value="User"
                    checked={selectedRole === 'User'}
                    onChange={(e) => setSelectedRole(e.target.value as 'User' | 'Admin')}
                    className="accent-primary"
                  />
                  <span className="text-sm text-foreground">User - Standard access to dashboard</span>
                </label>
                <label className="flex items-center gap-2.5 p-3 rounded-xl border border-border/60 cursor-pointer hover:bg-secondary/30 transition-colors">
                  <input
                    type="radio"
                    value="Admin"
                    checked={selectedRole === 'Admin'}
                    onChange={(e) => setSelectedRole(e.target.value as 'User' | 'Admin')}
                    className="accent-primary"
                  />
                  <span className="text-sm text-foreground">Admin - Full administrative access</span>
                </label>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={closeRoleModal} className="rounded-lg">
                Cancel
              </Button>
              <button
                onClick={handleApproveUser}
                disabled={processingUser === selectedUserForApproval.id}
                className="btn-action-success"
              >
                {processingUser === selectedUserForApproval.id ? 'Approving...' : 'Approve'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create User Modal */}
      <Dialog open={showCreateModal} onOpenChange={setShowCreateModal}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Create New User</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Username</label>
              <Input
                value={newUser.username}
                onChange={(e) => setNewUser({...newUser, username: e.target.value})}
                placeholder="Enter username"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Email</label>
              <Input
                type="email"
                value={newUser.email}
                onChange={(e) => setNewUser({...newUser, email: e.target.value})}
                placeholder="Enter email"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Role</label>
              <Select value={newUser.role} onValueChange={(value: 'User' | 'Admin') => setNewUser({...newUser, role: value})}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="User">User</SelectItem>
                  <SelectItem value="Admin">Admin</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Status</label>
              <Select value={newUser.status} onValueChange={(value: 'Pending' | 'Approved' | 'Rejected') => setNewUser({...newUser, status: value})}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="Pending">Pending</SelectItem>
                  <SelectItem value="Approved">Approved</SelectItem>
                  <SelectItem value="Rejected">Rejected</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="flex justify-end gap-2 pt-4">
              <Button variant="outline" onClick={() => setShowCreateModal(false)} className="rounded-lg">
                Cancel
              </Button>
              <Button onClick={handleCreateUser} disabled={processingUser === -1} className="btn-action-success rounded-lg">
                <Save className="w-4 h-4" />
                {processingUser === -1 ? 'Creating...' : 'Create User'}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      {/* Edit User Modal */}
      <Dialog open={showEditModal} onOpenChange={setShowEditModal}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Edit User</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Username</label>
              <Input
                value={editUser.username}
                onChange={(e) => setEditUser({...editUser, username: e.target.value})}
                placeholder="Enter username"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Email</label>
              <Input
                type="email"
                value={editUser.email}
                onChange={(e) => setEditUser({...editUser, email: e.target.value})}
                placeholder="Enter email"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Role</label>
              <Select value={editUser.role} onValueChange={(value: 'User' | 'Admin') => setEditUser({...editUser, role: value})}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="User">User</SelectItem>
                  <SelectItem value="Admin">Admin</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div>
              <label className="block text-sm font-medium text-foreground/80 mb-1">Status</label>
              <Select value={editUser.status} onValueChange={(value: 'Pending' | 'Approved' | 'Rejected') => setEditUser({...editUser, status: value})}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="Pending">Pending</SelectItem>
                  <SelectItem value="Approved">Approved</SelectItem>
                  <SelectItem value="Rejected">Rejected</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="flex justify-end gap-2 pt-4">
              <Button variant="outline" onClick={() => setShowEditModal(false)} className="rounded-lg">
                Cancel
              </Button>
              <Button onClick={handleUpdateUser} disabled={processingUser === editingUser?.id} className="btn-action-primary rounded-lg">
                <Save className="w-4 h-4" />
                {processingUser === editingUser?.id ? 'Updating...' : 'Update User'}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default AuthorizeUsers;