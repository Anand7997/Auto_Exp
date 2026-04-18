import { useLocation } from "react-router-dom";
import { useEffect } from "react";
import { motion } from '@/components/ui/motion';
import { ArrowLeft } from 'lucide-react';
import { Button } from '@/components/ui/button';

const NotFound = () => {
  const location = useLocation();

  useEffect(() => {
    console.error(
      "404 Error: User attempted to access non-existent route:",
      location.pathname
    );
  }, [location.pathname]);

  return (
    <div className="min-h-screen mesh-gradient flex items-center justify-center p-4">
      <motion.div
        className="text-center max-w-md"
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: 'spring', stiffness: 120, damping: 14 }}
      >
        <div className="relative inline-block mb-6">
          <span className="text-8xl font-extrabold gradient-text tabular-nums tracking-tighter">404</span>
        </div>
        <h1 className="text-xl font-semibold text-foreground mb-2">Page not found</h1>
        <p className="text-muted-foreground text-sm mb-8 leading-relaxed">
          The page <code className="px-1.5 py-0.5 rounded-md bg-muted text-xs font-mono text-foreground/70">{location.pathname}</code> doesn't exist or has been moved.
        </p>
        <Button
          asChild
          className="bg-gradient-to-r from-purple-600 to-violet-600 hover:from-purple-500 hover:to-violet-500 text-white shadow-lg shadow-purple-500/20 rounded-xl h-10 px-6"
        >
          <a href="/">
            <ArrowLeft className="w-4 h-4 mr-2" />
            Back to Home
          </a>
        </Button>
      </motion.div>
    </div>
  );
};

export default NotFound;
