/**
 * Phase 4B - AI-assisted authoring and maintenance panel.
 *
 * Features:
 *  1. AI BRD summarization to draft modules
 *  2. AI locator healing with confidence scoring
 *  3. AI failure triage
 *  4. AI impact suggestions after UI changes
 */

import React, { useState, useRef } from 'react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import {
  ArrowLeft,
  Brain,
  FileText,
  Target,
  AlertTriangle,
  Layers,
  Loader2,
  Sparkles,
  Copy,
  Save,
  Wand2,
} from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { useAIStream } from '@/hooks/useAIStream';
import {
  aiSummarizeBrdToModules,
  aiHealLocator,
  aiTriageFailure,
  aiSuggestImpact,
} from '@/services/phase4Service';
import { reusableDesignService, ReusableBusinessModuleStep } from '@/services/reusableDesignService';

interface AIAssistPanelProps {
  onBack?: () => void;
}

const AIAssistPanel: React.FC<AIAssistPanelProps> = ({ onBack }) => {
  return (
    <div className="w-full min-w-0 overflow-x-hidden px-4 py-6 sm:px-6">
      <div className="mx-auto w-full max-w-7xl space-y-6">
        <Card className="border-gray-200 bg-white">
          <CardHeader>
            <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex min-w-0 items-center space-x-3">
                <div className="flex h-12 w-12 items-center justify-center rounded-lg bg-gradient-to-br from-violet-500 to-fuchsia-600">
                  <Brain className="h-6 w-6 text-white" />
                </div>
                <div className="min-w-0">
                  <CardTitle className="text-2xl text-gray-900">AI Assist</CardTitle>
                  <p className="text-gray-600">AI-powered authoring, healing &amp; triage</p>
                </div>
              </div>
              {onBack && (
                <Button variant="outline" onClick={onBack} className="w-full border-gray-200 sm:w-auto">
                  <ArrowLeft className="mr-2 h-4 w-4" /> Back
                </Button>
              )}
            </div>
          </CardHeader>
        </Card>

        <Tabs defaultValue="chat" className="w-full min-w-0 space-y-6">
          <TabsList className="grid h-auto w-full grid-cols-3 gap-2 rounded-xl bg-muted/60 p-2 xl:grid-cols-5">
            <TabsTrigger value="chat" className="w-full whitespace-normal px-2 py-2 text-center text-xs sm:text-sm">
              💬 Chat
            </TabsTrigger>
            <TabsTrigger value="brd" className="w-full whitespace-normal px-2 py-2 text-center text-xs sm:text-sm">
              BRD to Modules
            </TabsTrigger>
            <TabsTrigger value="heal" className="w-full whitespace-normal px-2 py-2 text-center text-xs sm:text-sm">
              Locator Healing
            </TabsTrigger>
            <TabsTrigger value="triage" className="w-full whitespace-normal px-2 py-2 text-center text-xs sm:text-sm">
              Failure Triage
            </TabsTrigger>
            <TabsTrigger value="impact" className="w-full whitespace-normal px-2 py-2 text-center text-xs sm:text-sm">
              Impact Analysis
            </TabsTrigger>
          </TabsList>

          <TabsContent value="chat" className="w-full min-w-0">
            <AIChatTab />
          </TabsContent>
          <TabsContent value="brd" className="w-full min-w-0">
            <BrdToModulesTab />
          </TabsContent>
          <TabsContent value="heal" className="w-full min-w-0">
            <LocatorHealingTab />
          </TabsContent>
          <TabsContent value="triage" className="w-full min-w-0">
            <FailureTriageTab />
          </TabsContent>
          <TabsContent value="impact" className="w-full min-w-0">
            <ImpactAnalysisTab />
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
};

export default AIAssistPanel;

function BrdToModulesTab() {
  const [brdText, setBrdText] = useState('');
  const [projectName, setProjectName] = useState('');
  const [projectId, setProjectId] = useState('');
  const [loading, setLoading] = useState(false);
  const [savingModuleIndex, setSavingModuleIndex] = useState<number | null>(null);
  const [savedModuleIds, setSavedModuleIds] = useState<Record<number, number>>({});
  const [result, setResult] = useState<any>(null);
  const { toast } = useToast();
  const { streamText, isStreaming, startStream, reset: resetStream } = useAIStream();
  const streamBoxRef = useRef<HTMLDivElement>(null);

  // Auto-scroll the stream preview as text arrives
  React.useEffect(() => {
    if (streamBoxRef.current) {
      streamBoxRef.current.scrollTop = streamBoxRef.current.scrollHeight;
    }
  }, [streamText]);

  const handleSubmit = async () => {
    if (!brdText.trim()) {
      toast({ title: 'Enter BRD content', variant: 'destructive' });
      return;
    }

    setLoading(true);
    setResult(null);
    resetStream();

    const systemPrompt =
      'You are a senior QA architect. Given a BRD (Business Requirements Document), ' +
      'identify the key reusable business workflows and produce a JSON array of ' +
      'draft business modules that a test automation team can use.\n\n' +
      'Each module must have: module_name, description, suggested_steps (array of ' +
      '{step_order, step_description, suggested_action_type, suggested_page_hint}).\n' +
      'Focus on reusability — extract common journeys like login, search, checkout, form-fill.\n' +
      'Return valid JSON only.';

    const userPrompt =
      `Analyze the following BRD content and extract up to 8 reusable business modules.\n\n` +
      `Project: ${projectName || 'Unknown'}\n\n` +
      `BRD CONTENT (truncated to 12000 chars):\n${brdText.slice(0, 12000)}\n\n` +
      `OUTPUT JSON SHAPE:\n{"modules":[{"module_name":"...","description":"...","suggested_steps":[{"step_order":1,"step_description":"...","suggested_action_type":"NAVIGATE","suggested_page_hint":"..."}]}],"summary":"..."}`;

    try {
      const fullText = await startStream({
        system_prompt: systemPrompt,
        user_prompt: userPrompt,
        max_tokens: 4000,
      });

      // Parse the JSON from the streamed text
      const jsonMatch = fullText.match(/\{[\s\S]*\}/);
      if (!jsonMatch) throw new Error('AI did not return valid JSON');
      const parsed = JSON.parse(jsonMatch[0]);
      const modules = Array.isArray(parsed.modules) ? parsed.modules : [];
      setResult({
        modules,
        module_count: modules.length,
        brd_summary: parsed.summary || '',
      });
      setSavedModuleIds({});
    } catch (e: any) {
      toast({ title: 'Error', description: e.message, variant: 'destructive' });
    } finally {
      setLoading(false);
    }
  };

  const normalizeDraftAction = (action: string) => {
    const raw = String(action || '').trim().toUpperCase();
    const aliases: Record<string, string> = {
      NAVIGATE: 'OPEN_BROWSER',
      GO_TO: 'OPEN_BROWSER',
      TYPE_TEXT: 'CLICK_AND_TYPE',
      ENTER_TEXT: 'CLICK_AND_TYPE',
      INPUT: 'CLICK_AND_TYPE',
      SELECT_OPTION: 'CLICK_AND_SELECT',
      VERIFY: 'ASSERTION',
      ASSERT: 'ASSERTION',
      SCROLL: 'SMART_WAIT',
    };

    return aliases[raw] || raw || 'CLICK';
  };

  const toBusinessModuleSteps = (mod: any): ReusableBusinessModuleStep[] => {
    const steps = Array.isArray(mod?.suggested_steps) ? mod.suggested_steps : [];
    return steps.map((step: any, index: number) => ({
      step_order: Number(step.step_order) || index + 1,
      step_description: String(step.step_description || '').trim() || `Step ${index + 1}`,
      page_name: String(step.suggested_page_hint || '').trim() || null,
      object_name: String(step.suggested_object_name || '').trim() || null,
      action_type: normalizeDraftAction(step.suggested_action_type),
      xpath_snapshot: String(step.suggested_xpath || '').trim() || null,
      value_template: String(step.suggested_value_template || '').trim() || null,
      source_object_id: null,
    }));
  };

  const handleSaveDraftModule = async (mod: any, index: number) => {
    const moduleName = String(mod?.module_name || '').trim();
    const steps = toBusinessModuleSteps(mod);

    if (!moduleName || steps.length === 0) {
      toast({
        title: 'Draft module incomplete',
        description: 'A module name and at least one step are required.',
        variant: 'destructive',
      });
      return;
    }

    const parsedProjectId = projectId.trim() ? Number(projectId) : null;
    if (projectId.trim() && !Number.isFinite(parsedProjectId)) {
      toast({
        title: 'Invalid project ID',
        description: 'Use a numeric project ID or leave it blank.',
        variant: 'destructive',
      });
      return;
    }

    setSavingModuleIndex(index);
    try {
      const saved = await reusableDesignService.createBusinessModule({
        project_id: parsedProjectId,
        module_name: moduleName,
        description: String(mod.description || ''),
        steps,
        status: 'draft',
      });
      setSavedModuleIds(previous => ({ ...previous, [index]: saved.id }));
      toast({
        title: 'Draft Module Saved',
        description: `"${saved.module_name}" is now a reusable draft module.`,
      });
    } catch (e: any) {
      toast({ title: 'Save failed', description: e.message, variant: 'destructive' });
    } finally {
      setSavingModuleIndex(null);
    }
  };

  return (
    <div className="w-full min-w-0 space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <FileText className="h-4 w-4" /> BRD Content
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <Label className="text-xs">Project Name (optional)</Label>
              <Input value={projectName} onChange={e => setProjectName(e.target.value)} placeholder="e.g. IRCTC" />
            </div>
            <div>
              <Label className="text-xs">Project ID for saved drafts (optional)</Label>
              <Input value={projectId} onChange={e => setProjectId(e.target.value)} placeholder="e.g. 12" />
            </div>
          </div>
          <div>
            <Label className="text-xs">Paste BRD content below</Label>
            <Textarea
              rows={8}
              value={brdText}
              onChange={e => setBrdText(e.target.value)}
              placeholder="Paste your BRD requirements here..."
            />
          </div>
          <Button onClick={handleSubmit} disabled={loading || isStreaming} className="bg-violet-600 text-white hover:bg-violet-700">
            {loading || isStreaming ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Sparkles className="mr-2 h-4 w-4" />}
            {isStreaming ? 'AI Generating...' : 'Generate Modules'}
          </Button>
        </CardContent>
      </Card>

      {isStreaming && (
        <Card className="border-violet-200 bg-violet-50/40">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm text-violet-700">
              <Sparkles className="h-4 w-4 animate-pulse" /> Live AI Output
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div
              ref={streamBoxRef}
              className="max-h-48 overflow-y-auto rounded bg-white/60 p-3 font-mono text-xs text-gray-700 whitespace-pre-wrap"
            >
              {streamText || 'Waiting for AI response...'}
            </div>
          </CardContent>
        </Card>
      )}

      {result && (
        <Card className="border-violet-200">
          <CardHeader>
            <CardTitle className="text-base">Generated {result.module_count} Module(s)</CardTitle>
            <p className="text-xs text-gray-500">
              AI output stays advisory until you explicitly save a module as a draft.
            </p>
          </CardHeader>
          <CardContent className="min-w-0 space-y-4">
            {result.brd_summary && <p className="text-sm italic text-gray-600">{result.brd_summary}</p>}
            {(result.modules || []).map((mod: any, idx: number) => (
              <Card key={idx} className="border">
                <CardContent className="min-w-0 space-y-2 p-4">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="min-w-0">
                      <h4 className="font-semibold text-gray-900">{mod.module_name}</h4>
                      <p className="text-sm text-gray-500">{mod.description}</p>
                    </div>
                    <Button
                      size="sm"
                      variant={savedModuleIds[idx] ? 'outline' : 'default'}
                      disabled={savingModuleIndex === idx || Boolean(savedModuleIds[idx])}
                      onClick={() => void handleSaveDraftModule(mod, idx)}
                      className={
                        savedModuleIds[idx]
                          ? 'border-green-200 text-green-700'
                          : 'bg-violet-600 text-white hover:bg-violet-700'
                      }
                    >
                      {savingModuleIndex === idx ? (
                        <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                      ) : (
                        <Save className="mr-1 h-3 w-3" />
                      )}
                      {savedModuleIds[idx] ? `Saved #${savedModuleIds[idx]}` : 'Save Draft'}
                    </Button>
                  </div>
                  <div className="space-y-1">
                    {(mod.suggested_steps || []).map((step: any, si: number) => (
                      <div key={si} className="flex flex-wrap items-center gap-2 rounded bg-gray-50 px-2 py-1 text-sm">
                        <Badge variant="outline" className="text-xs">
                          {step.suggested_action_type}
                        </Badge>
                        <span className="min-w-0 flex-1 break-words">{step.step_description}</span>
                        {step.suggested_page_hint && (
                          <span className="text-xs text-gray-400 lg:ml-auto">{step.suggested_page_hint}</span>
                        )}
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
            <p className="text-xs text-gray-400">Model: {result.model_used}</p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function LocatorHealingTab() {
  const [pageName, setPageName] = useState('');
  const [objectName, setObjectName] = useState('');
  const [xpath, setXpath] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [htmlSnippet, setHtmlSnippet] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const { toast } = useToast();

  const handleHeal = async () => {
    if (!pageName || !objectName || !xpath) {
      toast({ title: 'Fill required fields', variant: 'destructive' });
      return;
    }

    setLoading(true);
    try {
      const data = await aiHealLocator({
        page_name: pageName,
        object_name: objectName,
        current_xpath: xpath,
        error_message: errorMsg,
        page_html_snippet: htmlSnippet,
      });
      setResult(data);
    } catch (e: any) {
      toast({ title: 'Error', description: e.message, variant: 'destructive' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="w-full min-w-0 space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Target className="h-4 w-4" /> Broken Locator
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <Label className="text-xs">Page Name *</Label>
              <Input value={pageName} onChange={e => setPageName(e.target.value)} placeholder="Login Page" />
            </div>
            <div>
              <Label className="text-xs">Object Name *</Label>
              <Input value={objectName} onChange={e => setObjectName(e.target.value)} placeholder="Submit Button" />
            </div>
          </div>
          <div>
            <Label className="text-xs">Current XPath *</Label>
            <Input
              value={xpath}
              onChange={e => setXpath(e.target.value)}
              placeholder="//button[@id='submit']"
              className="font-mono text-sm"
            />
          </div>
          <div>
            <Label className="text-xs">Error Message</Label>
            <Input value={errorMsg} onChange={e => setErrorMsg(e.target.value)} placeholder="Element not found" />
          </div>
          <div>
            <Label className="text-xs">HTML Snippet (optional)</Label>
            <Textarea
              rows={3}
              value={htmlSnippet}
              onChange={e => setHtmlSnippet(e.target.value)}
              placeholder="<div>...</div>"
              className="font-mono text-xs"
            />
          </div>
          <Button onClick={handleHeal} disabled={loading} className="bg-teal-600 text-white hover:bg-teal-700">
            {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Wand2 className="mr-2 h-4 w-4" />}
            Heal Locator
          </Button>
        </CardContent>
      </Card>

      {result && (
        <Card className="border-teal-200">
          <CardHeader>
            <CardTitle className="text-base">Healed Suggestions</CardTitle>
          </CardHeader>
          <CardContent className="min-w-0 space-y-3">
            {result.root_cause_guess && (
              <p className="text-sm italic text-gray-600">Root cause: {result.root_cause_guess}</p>
            )}
            {(result.suggestions || []).map((suggestion: any, index: number) => (
              <div key={index} className="space-y-1 rounded-lg border bg-gray-50 p-3">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <span className="text-xs text-gray-400">Strategy: {suggestion.strategy}</span>
                  <ConfidenceBadge score={suggestion.confidence} />
                </div>
                <div className="break-all rounded border bg-white px-2 py-1 font-mono text-sm">{suggestion.xpath}</div>
                {suggestion.css_selector && (
                  <div className="break-all font-mono text-xs text-gray-400">{suggestion.css_selector}</div>
                )}
                <p className="text-sm text-gray-600">{suggestion.reasoning}</p>
                <Button
                  size="sm"
                  variant="ghost"
                  className="text-xs"
                  onClick={() => {
                    void navigator.clipboard.writeText(suggestion.xpath);
                  }}
                >
                  <Copy className="mr-1 h-3 w-3" /> Copy XPath
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function FailureTriageTab() {
  const [tcName, setTcName] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [executionId, setExecutionId] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const { toast } = useToast();

  const handleTriage = async () => {
    if (!tcName && !executionId) {
      toast({ title: 'Provide test case name or execution ID', variant: 'destructive' });
      return;
    }

    setLoading(true);
    try {
      const data = await aiTriageFailure({
        testcase_name: tcName,
        error_message: errorMessage,
        execution_id: executionId || undefined,
      });
      setResult(data);
    } catch (e: any) {
      toast({ title: 'Error', description: e.message, variant: 'destructive' });
    } finally {
      setLoading(false);
    }
  };

  const CATEGORY_COLORS: Record<string, string> = {
    locator_broken: 'bg-orange-100 text-orange-700',
    timing_flaky: 'bg-yellow-100 text-yellow-700',
    environment_issue: 'bg-blue-100 text-blue-700',
    test_data_issue: 'bg-purple-100 text-purple-700',
    application_bug: 'bg-red-100 text-red-700',
    network_error: 'bg-pink-100 text-pink-700',
    infrastructure: 'bg-gray-100 text-gray-700',
    unknown: 'bg-gray-100 text-gray-500',
  };

  return (
    <div className="w-full min-w-0 space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <AlertTriangle className="h-4 w-4" /> Failure Details
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <Label className="text-xs">Test Case Name</Label>
              <Input value={tcName} onChange={e => setTcName(e.target.value)} placeholder="Login Test" />
            </div>
            <div>
              <Label className="text-xs">Execution ID (auto-load from DB)</Label>
              <Input value={executionId} onChange={e => setExecutionId(e.target.value)} placeholder="42" />
            </div>
          </div>
          <div>
            <Label className="text-xs">Error Message</Label>
            <Textarea
              rows={4}
              value={errorMessage}
              onChange={e => setErrorMessage(e.target.value)}
              placeholder="Paste the error/stack trace here..."
              className="font-mono text-xs"
            />
          </div>
          <Button onClick={handleTriage} disabled={loading} className="bg-amber-600 text-white hover:bg-amber-700">
            {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Brain className="mr-2 h-4 w-4" />}
            Triage Failure
          </Button>
        </CardContent>
      </Card>

      {result && (
        <Card className="border-amber-200">
          <CardHeader>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <CardTitle className="text-base">Triage Result</CardTitle>
              <ConfidenceBadge score={result.confidence} />
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge className={CATEGORY_COLORS[result.category] || CATEGORY_COLORS.unknown}>
                {result.category.replace(/_/g, ' ')}
              </Badge>
              <Badge
                variant={
                  result.severity === 'critical' ? 'destructive' : result.severity === 'high' ? 'destructive' : 'outline'
                }
              >
                {result.severity}
              </Badge>
              {result.is_flaky && <Badge className="bg-yellow-100 text-yellow-700">Flaky</Badge>}
            </div>
            <p className="text-sm font-medium text-gray-900">{result.summary}</p>
            <div>
              <Label className="text-xs text-gray-500">Root Cause</Label>
              <p className="text-sm text-gray-700">{result.root_cause}</p>
            </div>
            <div>
              <Label className="text-xs text-gray-500">Suggested Fix</Label>
              <p className="text-sm text-gray-700">{result.suggested_fix}</p>
            </div>
            <p className="text-xs text-gray-400">Model: {result.model_used}</p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ImpactAnalysisTab() {
  const [pageName, setPageName] = useState('');
  const [changedObjectsText, setChangedObjectsText] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const { toast } = useToast();

  const handleAnalyze = async () => {
    if (!pageName.trim()) {
      toast({ title: 'Page name required', variant: 'destructive' });
      return;
    }

    let objects: any[];
    try {
      objects = JSON.parse(changedObjectsText || '[]');
      if (!Array.isArray(objects) || objects.length === 0) {
        throw new Error();
      }
    } catch {
      toast({
        title: 'Invalid changed_objects JSON',
        description: 'Provide an array of {object_name, old_xpath, new_xpath}',
        variant: 'destructive',
      });
      return;
    }

    setLoading(true);
    try {
      const data = await aiSuggestImpact({ page_name: pageName, changed_objects: objects });
      setResult(data);
    } catch (e: any) {
      toast({ title: 'Error', description: e.message, variant: 'destructive' });
    } finally {
      setLoading(false);
    }
  };

  const ACTION_COLORS: Record<string, string> = {
    update_locator: 'bg-red-100 text-red-700',
    rerun: 'bg-yellow-100 text-yellow-700',
    review: 'bg-blue-100 text-blue-700',
    no_action: 'bg-green-100 text-green-700',
  };

  return (
    <div className="w-full min-w-0 space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Layers className="h-4 w-4" /> UI Change Details
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <Label className="text-xs">Page Name *</Label>
            <Input value={pageName} onChange={e => setPageName(e.target.value)} placeholder="Login Page" />
          </div>
          <div>
            <Label className="text-xs">Changed Objects (JSON array)</Label>
            <Textarea
              rows={5}
              value={changedObjectsText}
              onChange={e => setChangedObjectsText(e.target.value)}
              className="font-mono text-xs"
              placeholder={`[\n  { "object_name": "submit_btn", "old_xpath": "//button[@id='submit']", "new_xpath": "//button[@data-testid='submit']" }\n]`}
            />
          </div>
          <Button onClick={handleAnalyze} disabled={loading} className="bg-indigo-600 text-white hover:bg-indigo-700">
            {loading ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Sparkles className="mr-2 h-4 w-4" />}
            Analyze Impact
          </Button>
        </CardContent>
      </Card>

      {result && (
        <Card className="border-indigo-200">
          <CardHeader>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <CardTitle className="text-base">Impact Analysis</CardTitle>
              <Badge
                variant={result.risk_level === 'critical' || result.risk_level === 'high' ? 'destructive' : 'outline'}
              >
                {result.risk_level} risk
              </Badge>
            </div>
          </CardHeader>
          <CardContent className="min-w-0 space-y-4">
            <p className="text-sm text-gray-700">{result.impact_summary}</p>

            {result.known_impacted_testcases?.length > 0 && (
              <div>
                <Label className="text-xs text-gray-500">Known Impacted Test Cases (from DB)</Label>
                <div className="mt-1 flex flex-wrap gap-1">
                  {result.known_impacted_testcases.map((tc: string, index: number) => (
                    <Badge key={index} variant="outline" className="text-xs">
                      {tc}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            <div>
              <Label className="text-xs text-gray-500">AI Recommendations</Label>
              <div className="mt-1 space-y-2">
                {(result.recommendations || []).map((rec: any, index: number) => (
                  <div
                    key={index}
                    className="flex flex-col gap-2 rounded bg-gray-50 p-2 text-sm sm:flex-row sm:items-center"
                  >
                    <Badge className={ACTION_COLORS[rec.action] || ACTION_COLORS.review}>
                      {rec.action.replace(/_/g, ' ')}
                    </Badge>
                    <span className="font-medium">{rec.testcase_name}</span>
                    <span className="min-w-0 flex-1 break-words text-gray-500">{rec.reason}</span>
                    <Badge variant="outline" className="text-xs sm:ml-auto">
                      {rec.priority}
                    </Badge>
                  </div>
                ))}
              </div>
            </div>

            {result.general_advice && (
              <div>
                <Label className="text-xs text-gray-500">General Advice</Label>
                <p className="text-sm text-gray-700">{result.general_advice}</p>
              </div>
            )}
            <p className="text-xs text-gray-400">Model: {result.model_used}</p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function AIChatTab() {
  const [messages, setMessages] = useState<{ role: 'user' | 'assistant'; text: string }[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const { toast } = useToast();
  const { streamText, isStreaming, startStream, reset: resetStream } = useAIStream();
  React.useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, streamText]);

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || sending || isStreaming) return;
    setInput('');
    setMessages(prev => [...prev, { role: 'user', text }]);
    setSending(true);
    resetStream();
    const conversationContext = messages
      .slice(-8)
      .map((m) => `${m.role === 'user' ? 'User' : 'Assistant'}: ${m.text}`)
      .join('\n');

    try {
      const fullReply = await startStream({
        system_prompt:
          'You are a helpful QA automation assistant. Answer concisely and practically. ' +
          'Help the user design, debug, and improve test cases.',
        user_prompt: `${conversationContext ? `Conversation so far:\n${conversationContext}\n\n` : ''}User: ${text}`,
        max_tokens: 800,
        temperature: 0.5,
      });
      setMessages(prev => [...prev, { role: 'assistant', text: fullReply }]);
    } catch (e: any) {
      toast({ title: 'Chat error', description: e.message, variant: 'destructive' });
    } finally {
      setSending(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void sendMessage(); }
  };

  return (
    <Card className="glass-card border-border/30">
      <CardHeader className="pb-2">
        <CardTitle className="text-base flex items-center gap-2">
          <Brain className="h-4 w-4 text-primary" />
          AI QA Assistant
        </CardTitle>
        <p className="text-xs text-muted-foreground">Ask about test design, locators, failures, or automation strategy. Conversation is remembered for this session.</p>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* Message list */}
        <div ref={scrollRef} className="h-80 overflow-y-auto space-y-3 rounded-lg border border-border/30 bg-muted/20 p-3">
          {messages.length === 0 && !isStreaming && (
            <p className="text-xs text-muted-foreground text-center pt-8">
              Ask anything about your test cases, locators, or test strategy.
            </p>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${
                m.role === 'user'
                  ? 'bg-primary text-primary-foreground'
                  : 'bg-card border border-border/40 text-foreground'
              }`}>
                {m.text}
              </div>
            </div>
          ))}
          {isStreaming && (
            <div className="flex justify-start">
              <div className="max-w-[85%] rounded-xl px-3 py-2 text-sm bg-card border border-border/40 text-foreground">
                {streamText || <span className="animate-pulse text-muted-foreground">Thinking…</span>}
              </div>
            </div>
          )}
        </div>

        {/* Input */}
        <div className="flex gap-2">
          <Textarea
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask about test design, locators, failures… (Enter to send)"
            rows={2}
            className="flex-1 resize-none text-sm"
            disabled={sending || isStreaming}
          />
          <Button
            onClick={sendMessage}
            disabled={!input.trim() || sending || isStreaming}
            className="self-end bg-primary text-primary-foreground"
            size="sm"
          >
            {sending || isStreaming ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function ConfidenceBadge({ score }: { score: number }) {
  const pct = Math.round(score * 100);
  const color =
    pct >= 75
      ? 'bg-green-100 text-green-700'
      : pct >= 50
        ? 'bg-yellow-100 text-yellow-700'
        : 'bg-red-100 text-red-700';

  return <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${color}`}>{pct}% confidence</span>;
}
