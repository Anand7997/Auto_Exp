import React, { useState, useMemo } from 'react';
import { Input } from '@/components/ui/input';
import { Badge } from '@/components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Button } from '@/components/ui/button';
import { Progress } from '@/components/ui/progress';
import { Database, FileText, Search, Loader2, Sparkles, CheckCircle, AlertTriangle } from 'lucide-react';
import { motion } from '@/components/ui/motion';
import type { Project, Module, TestCase, BRDFile, AIGenerationResult } from '@/services/aiWorkflowService';

/* ── Generic Entity Selection Modal ──────────────────────────────────── */
export function EntityModal<T extends { id: number }>({ open, onClose, title, entities, loading, onSelect, renderItem, searchField, emptyMsg = 'No items found' }: {
  open: boolean; onClose: () => void; title: string; entities: T[]; loading: boolean;
  onSelect: (e: T) => void; renderItem: (e: T) => React.ReactNode; searchField: keyof T; emptyMsg?: string;
}) {
  const [q, setQ] = useState('');
  const list = useMemo(() => {
    if (!q.trim()) return entities;
    return entities.filter((e) => String(e[searchField]).toLowerCase().includes(q.toLowerCase()));
  }, [entities, q, searchField]);

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[80vh]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Database className="w-5 h-5 text-purple-500" />
            {title}
          </DialogTitle>
        </DialogHeader>
        <div className="relative mb-3">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <Input placeholder="Search..." value={q} onChange={(e) => setQ(e.target.value)} className="pl-9" />
        </div>
        <ScrollArea className="max-h-[50vh]">
          {loading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="w-6 h-6 animate-spin text-purple-500" />
              <span className="ml-2 text-sm text-muted-foreground">Loading...</span>
            </div>
          ) : list.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground text-sm">{emptyMsg}</div>
          ) : (
            <div className="space-y-1.5">
              {list.map((ent) => (
                <motion.button
                  key={ent.id}
                  onClick={() => { onSelect(ent); onClose(); }}
                  className="w-full text-left p-3 rounded-lg border border-border/50 hover:border-purple-500/50 hover:bg-purple-500/5 transition-all"
                  whileHover={{ scale: 1.01 }}
                  whileTap={{ scale: 0.99 }}
                >
                  {renderItem(ent)}
                </motion.button>
              ))}
            </div>
          )}
        </ScrollArea>
      </DialogContent>
    </Dialog>
  );
}

/* ── File Selection Modal ────────────────────────────────────────────── */
export function FileModal({ open, onClose, files, loading, onSelect }: {
  open: boolean; onClose: () => void; files: BRDFile[]; loading: boolean; onSelect: (f: BRDFile) => void;
}) {
  const [q, setQ] = useState('');
  const [tf, setTf] = useState('all');
  const [mf, setMf] = useState('all');
  const types = useMemo(() => ['all', ...Array.from(new Set(files.map((f) => f.file_type)))], [files]);
  const modes = useMemo(
    () => ['all', ...Array.from(new Set(files.map((f) => f.upload_mode || f.type || 'brd-generation')))],
    [files]
  );
  const list = useMemo(() => {
    let r = files;
    if (tf !== 'all') r = r.filter((f) => f.file_type === tf);
    if (mf !== 'all') r = r.filter((f) => (f.upload_mode || f.type || 'brd-generation') === mf);
    if (q.trim()) {
      const needle = q.toLowerCase();
      r = r.filter((f) =>
        f.filename.toLowerCase().includes(needle) ||
        (f.original_name || '').toLowerCase().includes(needle)
      );
    }
    return r;
  }, [files, mf, q, tf]);

  const formatUploadMode = (mode?: string) =>
    mode === 'direct-implementation' ? 'Direct Test Implementation' : 'BRD Test Generation [AI]';

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-lg max-h-[80vh]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <FileText className="w-5 h-5 text-cyan-500" />
            Select Document
          </DialogTitle>
        </DialogHeader>
        <div className="space-y-3">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
            <Input placeholder="Search files..." value={q} onChange={(e) => setQ(e.target.value)} className="pl-9" />
          </div>
          <div className="space-y-2">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Flow</p>
            <div className="flex gap-1.5 flex-wrap">
              {modes.map((mode) => (
                <Badge
                  key={mode}
                  variant={mf === mode ? 'default' : 'outline'}
                  className="cursor-pointer text-xs"
                  onClick={() => setMf(mode)}
                >
                  {mode === 'all' ? 'All flows' : formatUploadMode(mode)}
                </Badge>
              ))}
            </div>
          </div>
          <div className="flex gap-1.5 flex-wrap">
            {types.map((t) => (
              <Badge
                key={t}
                variant={tf === t ? 'default' : 'outline'}
                className="cursor-pointer text-xs capitalize"
                onClick={() => setTf(t)}
              >
                {t}
              </Badge>
            ))}
          </div>
        </div>
        <ScrollArea className="max-h-[45vh] mt-2">
          {loading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="w-6 h-6 animate-spin text-cyan-500" />
            </div>
          ) : list.length === 0 ? (
            <div className="text-center py-12 text-muted-foreground text-sm">No documents found</div>
          ) : (
            <div className="space-y-1.5">
              {list.map((file) => (
                <motion.button
                  key={file.id}
                  onClick={() => { onSelect(file); onClose(); }}
                  className="w-full text-left p-3 rounded-lg border border-border/50 hover:border-cyan-500/50 hover:bg-cyan-500/5 transition-all"
                  whileHover={{ scale: 1.01 }}
                  whileTap={{ scale: 0.99 }}
                >
                  <div className="flex items-center gap-3">
                    <div className="p-2 rounded-lg bg-cyan-500/10">
                      <FileText className="w-4 h-4 text-cyan-500" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium truncate">{file.filename}</p>
                      {file.original_name && file.original_name !== file.filename && (
                        <p className="text-xs text-muted-foreground truncate">{file.original_name}</p>
                      )}
                      <p className="text-xs text-muted-foreground">
                        {file.file_type} • {file.uploaded_at ? new Date(file.uploaded_at).toLocaleDateString() : 'N/A'}
                      </p>
                    </div>
                    <Badge variant="outline" className="text-xs capitalize flex-shrink-0">
                      {file.file_type}
                    </Badge>
                  </div>
                </motion.button>
              ))}
            </div>
          )}
        </ScrollArea>
      </DialogContent>
    </Dialog>
  );
}

/* ── Steps Preview Modal ─────────────────────────────────────────────── */
export function PreviewModal({ open, onClose, result, onSave, saving, savedCount, saveError }: {
  open: boolean; onClose: () => void; result: AIGenerationResult | null; onSave: () => void; saving: boolean;
  savedCount?: number | null; saveError?: string | null;
}) {
  if (!result) return null;
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-3xl max-h-[85vh]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-purple-500" />
            AI Generated Test Steps
          </DialogTitle>
        </DialogHeader>

        <div className="flex items-center gap-4 mb-3">
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">Confidence:</span>
            <Progress value={result.confidence_score * 100} className="w-24 h-2" />
            <span className="text-xs font-medium">{Math.round(result.confidence_score * 100)}%</span>
          </div>
          <Badge variant="outline" className="text-xs">{result.model_used}</Badge>
          <Badge variant="outline" className="text-xs">{result.steps.length} steps</Badge>
        </div>

        {result.warnings.length > 0 && (
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3 mb-3">
            <div className="flex items-center gap-2 mb-1">
              <AlertTriangle className="w-4 h-4 text-amber-500" />
              <span className="text-xs font-medium text-amber-600 dark:text-amber-400">Warnings</span>
            </div>
            <ul className="text-xs text-muted-foreground space-y-0.5">
              {result.warnings.map((w, i) => (
                <li key={i}>• {w}</li>
              ))}
            </ul>
          </div>
        )}

        {savedCount !== null && !saveError && (
          <div className="bg-green-500/10 border border-green-500/30 rounded-lg p-3 mb-3">
            <div className="flex items-center gap-2">
              <CheckCircle className="w-4 h-4 text-green-500" />
              <span className="text-xs font-medium text-green-600 dark:text-green-400">
                {savedCount} generated steps were saved automatically.
              </span>
            </div>
          </div>
        )}

        {saveError && (
          <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 mb-3">
            <div className="flex items-center gap-2 mb-1">
              <AlertTriangle className="w-4 h-4 text-red-500" />
              <span className="text-xs font-medium text-red-600 dark:text-red-400">Save failed</span>
            </div>
            <p className="text-xs text-muted-foreground">{saveError}</p>
          </div>
        )}

        <ScrollArea className="max-h-[50vh]">
          <div className="border rounded-lg overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-muted/50 border-b">
                  <th className="px-3 py-2 text-left font-medium">#</th>
                  <th className="px-3 py-2 text-left font-medium">Description</th>
                  <th className="px-3 py-2 text-left font-medium">Page</th>
                  <th className="px-3 py-2 text-left font-medium">Element</th>
                  <th className="px-3 py-2 text-left font-medium">Action</th>
                  <th className="px-3 py-2 text-left font-medium">Value</th>
                </tr>
              </thead>
              <tbody>
                {result.steps.map((s, i) => (
                  <tr key={i} className="border-b last:border-0 hover:bg-muted/30">
                    <td className="px-3 py-2 text-muted-foreground">{s.step_no}</td>
                    <td className="px-3 py-2 max-w-[200px] truncate">{s.test_step_description}</td>
                    <td className="px-3 py-2">
                      <Badge variant="outline" className="text-[10px]">{s.page}</Badge>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px]">
                      {s.positional_hint && (
                        <span className="text-purple-500 mr-1">[{s.positional_hint}]</span>
                      )}
                      {s.element_name}
                    </td>
                    <td className="px-3 py-2">
                      <Badge className="text-[10px] bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/30">
                        {s.action_type}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 font-mono text-[10px] max-w-[100px] truncate">
                      {s.values || '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </ScrollArea>

        <div className="flex justify-end gap-2 mt-3">
          <Button variant="outline" onClick={onClose} size="sm">
            {savedCount !== null && !saveError ? 'Close' : 'Cancel'}
          </Button>
          {(saveError || savedCount === null) && (
            <Button
              onClick={onSave}
              disabled={saving}
              size="sm"
              className="bg-gradient-to-r from-purple-600 to-cyan-500 text-white hover:opacity-90"
            >
              {saving ? (
                <><Loader2 className="w-3.5 h-3.5 mr-1.5 animate-spin" />Saving...</>
              ) : (
                <><CheckCircle className="w-3.5 h-3.5 mr-1.5" />Save &amp; Apply</>
              )}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
