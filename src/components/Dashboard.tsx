import React, { useState, useEffect } from 'react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Avatar, AvatarFallback } from '@/components/ui/avatar';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import {
  User,
  Mail,
  Calendar,
  LogOut,
  Database,
  Sparkles,
  Zap,
  Activity,
  BarChart3,
  Settings,
  TestTube,
  Shield,
  Users,
  FunctionSquare
} from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import AuthorizeUsers from './AuthorizeUsers';
import AuthorizeFunctions from './AuthorizeFunctions';
import LogoImage from '@/qa-talyst-logo.svg';

interface User {
  id: number;
  username: string;
  email: string;
  role?: string;
  last_login: string;
}

interface DashboardProps {
  user: User;
  onLogout: () => void;
  onEnterApp: () => void;
}

const Dashboard: React.FC<DashboardProps> = ({ user, onLogout, onEnterApp }) => {
  const [currentTime, setCurrentTime] = useState(new Date());
  const { toast } = useToast();

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date());
    }, 1000);

    return () => clearInterval(timer);
  }, []);

  const handleLogout = () => {
    toast({
      title: "Logged Out",
      description: "You have been successfully logged out.",
    });
    onLogout();
  };

  const formatLastLogin = (lastLogin: string) => {
    try {
      const date = new Date(lastLogin);
      return date.toLocaleString();
    } catch {
      return 'Never';
    }
  };

  return (
    <div className="min-h-screen mesh-gradient particle-bg">
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <div className="absolute inset-0 flex items-center justify-center">
          <img
            src={LogoImage}
            alt=""
            aria-hidden="true"
            className="w-[min(64vw,720px)] max-w-none opacity-[0.07] select-none"
          />
        </div>
      </div>

      {/* Floating orbs */}
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <div className="absolute -top-40 -right-40 w-80 h-80 bg-purple-600/10 rounded-full blur-[100px] animate-morph" />
        <div className="absolute -bottom-40 -left-40 w-96 h-96 bg-cyan-500/10 rounded-full blur-[120px] animate-morph" style={{ animationDelay: '3s' }} />
      </div>

      {/* Header */}
      <div className="relative z-10 border-b border-border/50 glass-effect">
        <div className="container mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="relative">
                <div className="absolute inset-0 bg-purple-600/30 rounded-lg blur-md animate-pulse-glow" />
                <div className="relative w-10 h-10 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-lg flex items-center justify-center shadow-lg">
                  <Sparkles className="w-6 h-6 text-white" />
                </div>
              </div>
              <div>
                <h1 className="text-xl font-bold gradient-text">
                  QA-talyst Dashboard
                </h1>
                <p className="text-sm text-muted-foreground">
                  Welcome back, <span className="text-purple-600 font-medium">{user.username}</span>
                </p>
              </div>
            </div>
            <div className="flex items-center space-x-4">
              <div className="text-right">
                <p className="text-sm text-muted-foreground">
                  {currentTime.toLocaleDateString()} {currentTime.toLocaleTimeString()}
                </p>
                <Badge variant="outline" className="text-xs bg-green-500/10 text-green-600 border-green-500/30">
                  <Activity className="w-3 h-3 mr-1" />
                  Online
                </Badge>
              </div>
              <Button variant="outline" size="sm" onClick={handleLogout} className="border-border/50 hover:bg-red-500/10 hover:text-red-500 hover:border-red-500/30 transition-all duration-300">
                <LogOut className="w-4 h-4 mr-2" />
                Logout
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content */}
      <div className="relative z-10 container mx-auto px-6 py-8">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* User Profile Card */}
          <div className="lg:col-span-1 animate-slide-right">
            <Card className="glass-card border-border/30 overflow-hidden">
              <div className="h-[2px] bg-gradient-to-r from-purple-600 via-cyan-600 to-purple-600" />
              <CardHeader className="text-center pt-8">
                <div className="relative inline-flex mx-auto mb-4">
                  <div className="absolute inset-0 bg-purple-600/30 rounded-full blur-xl animate-pulse-glow" />
                  <Avatar className="w-20 h-20 relative">
                    <AvatarFallback className="text-2xl font-bold bg-gradient-to-br from-purple-600 to-cyan-600 text-white">
                      {user.username.charAt(0).toUpperCase()}
                    </AvatarFallback>
                  </Avatar>
                </div>
                <CardTitle className="text-xl gradient-text">{user.username}</CardTitle>
                <CardDescription className="text-muted-foreground">User ID: {user.id}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center space-x-3 p-2 rounded-lg bg-secondary/30">
                  <Mail className="w-4 h-4 text-purple-600" />
                  <span className="text-sm text-foreground/80">{user.email}</span>
                </div>
                <div className="flex items-center space-x-3 p-2 rounded-lg bg-secondary/30">
                  <Calendar className="w-4 h-4 text-cyan-600" />
                  <span className="text-sm text-foreground/80">
                    Last Login: {formatLastLogin(user.last_login)}
                  </span>
                </div>
                <Separator className="bg-border/30" />
                <div className="text-center space-y-2">
                  <Badge variant="outline" className="bg-green-500/10 text-green-600 border-green-500/30">
                    <Database className="w-3 h-3 mr-1" />
                    Active User
                  </Badge>
                  {user.role && (
                    <Badge variant="outline" className={`${user.role === 'Admin' ? 'bg-purple-500/10 text-purple-600 border-purple-500/30' : 'bg-cyan-500/10 text-cyan-600 border-cyan-500/30'}`}>
                      <Shield className="w-3 h-3 mr-1" />
                      {user.role}
                    </Badge>
                  )}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Main Dashboard Content */}
          <div className="lg:col-span-2 animate-slide-left">
            <Tabs defaultValue="dashboard" className="w-full">
              <TabsList className="grid w-full grid-cols-3 glass-card p-1 rounded-xl border-0">
                <TabsTrigger value="dashboard" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-purple-600 data-[state=active]:to-violet-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Dashboard</TabsTrigger>
                {user.role === 'Admin' && (
                  <>
                    <TabsTrigger value="users" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-cyan-600 data-[state=active]:to-blue-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">User Management</TabsTrigger>
                    <TabsTrigger value="functions" className="rounded-lg data-[state=active]:bg-gradient-to-r data-[state=active]:from-orange-600 data-[state=active]:to-red-600 data-[state=active]:text-white data-[state=active]:shadow-lg transition-all duration-300">Function Access</TabsTrigger>
                  </>
                )}
              </TabsList>

              <TabsContent value="dashboard" className="space-y-6 mt-6">
                {/* Welcome Message */}
                <Card className="overflow-hidden border-0 neon-glow-purple">
                  <div className="bg-gradient-to-r from-purple-600 via-violet-600 to-cyan-600 p-[1px] rounded-xl">
                    <CardContent className="p-6 bg-card rounded-xl">
                      <div className="flex items-center space-x-4">
                        <div className="relative">
                          <div className="absolute inset-0 bg-purple-600/30 rounded-xl blur-md animate-pulse-glow" />
                          <div className="relative w-12 h-12 bg-gradient-to-br from-purple-600 to-cyan-600 rounded-xl flex items-center justify-center">
                            <Zap className="w-6 h-6 text-white" />
                          </div>
                        </div>
                        <div>
                          <h2 className="text-2xl font-bold gradient-text">Welcome to QA-talyst!</h2>
                          <p className="text-muted-foreground">
                            QA-talyst is ready for your smart testing workflow.
                          </p>
                        </div>
                      </div>
                    </CardContent>
                  </div>
                </Card>

                {/* Quick Actions */}
                <Card className="glass-card border-border/30 overflow-hidden">
                  <div className="h-[2px] bg-gradient-to-r from-purple-600 to-cyan-600" />
                  <CardHeader>
                    <CardTitle className="flex items-center text-foreground">
                      <Settings className="w-5 h-5 mr-2 text-purple-600" />
                      Quick Actions
                    </CardTitle>
                    <CardDescription>
                      Access the main testing framework features
                    </CardDescription>
                  </CardHeader>
                  <CardContent>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <Button
                        onClick={onEnterApp}
                        className="h-20 flex flex-col items-center justify-center space-y-2 bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/25 hover:shadow-purple-500/40 transition-all duration-300 rounded-xl hover-lift"
                        size="lg"
                      >
                        <TestTube className="w-6 h-6" />
                        <span>Enter Testing Framework</span>
                      </Button>

                      <Button
                        variant="outline"
                        className="h-20 flex flex-col items-center justify-center space-y-2 border-border/50 bg-secondary/30 hover:bg-cyan-500/10 hover:border-cyan-500/30 transition-all duration-300 rounded-xl"
                        size="lg"
                        disabled
                      >
                        <BarChart3 className="w-6 h-6 text-cyan-500/50" />
                        <span className="text-muted-foreground">View Analytics</span>
                        <span className="text-xs text-muted-foreground/50">(Coming Soon)</span>
                      </Button>
                    </div>
                  </CardContent>
                </Card>

                {/* System Status */}
                <Card className="glass-card border-border/30 overflow-hidden">
                  <div className="h-[2px] bg-gradient-to-r from-green-600 to-cyan-600" />
                  <CardHeader>
                    <CardTitle className="flex items-center text-foreground">
                      <Activity className="w-5 h-5 mr-2 text-green-600" />
                      System Status
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      {[
                        { label: 'Database', status: 'Connected', color: 'green' },
                        { label: 'Backend', status: 'Running', color: 'green' },
                        { label: 'Frontend', status: 'Active', color: 'green' },
                        { label: 'Tests', status: 'Ready', color: 'yellow' }
                      ].map((item, i) => (
                        <div key={i} className="text-center p-3 rounded-xl bg-secondary/20 border border-border/30 hover-lift transition-all duration-300">
                          <div className={`w-3 h-3 ${item.color === 'green' ? 'bg-green-500 shadow-green-500/50' : 'bg-yellow-500 shadow-yellow-500/50'} rounded-full mx-auto mb-2 animate-pulse shadow-lg`}></div>
                          <p className="text-sm font-medium text-foreground">{item.label}</p>
                          <p className={`text-xs ${item.color === 'green' ? 'text-green-600/70' : 'text-yellow-600/70'}`}>{item.status}</p>
                        </div>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              </TabsContent>

              {user.role === 'Admin' && (
                <>
                  <TabsContent value="users" className="mt-6">
                    <AuthorizeUsers currentUser={user} />
                  </TabsContent>

                  <TabsContent value="functions" className="mt-6">
                    <AuthorizeFunctions onFunctionSelect={(func) => {
                      // Navigate to user management for the selected function
                      // This would need to be implemented based on the dashboard structure
                      console.log('Function selected:', func);
                    }} />
                  </TabsContent>
                </>
              )}
            </Tabs>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
