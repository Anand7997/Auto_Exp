import React, { useState, useEffect, useCallback, forwardRef, useImperativeHandle } from 'react';
import { Reorder } from 'framer-motion';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { Badge } from '@/components/ui/badge';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import {
  Edit, Trash2, ArrowUp, ArrowDown, PlusCircle, Save, X, RefreshCw,
  CheckCircle, Copy, Layers3, GripVertical, Sparkles,
} from 'lucide-react';
import { useToast } from '@/hooks/use-toast';
import { buildApiUrl } from '@/config/api';
import useAutoXPathRefresh from '@/hooks/useAutoXPathRefresh';
import ReusableDesignComposer from './ReusableDesignComposer';
import { DesignDatasetSummary, reusableDesignService } from '@/services/reusableDesignService';


// Chrome extension type declarations
declare global {
  interface Window {
    chrome: any;
    debugTestSteps?: (steps: any[], source?: string) => void;
  }
}

interface TestStep {
  id: number;
  tc_id: string;
  step_no: number;
  test_step_description: string;
  page?: string; // New: associated page name
  element_name: string;
  action_type: string;
  assertion_type?: string;
  secondary_action?: string;
  secondary_value?: string;
  xpath: string;
  values: string;
  expected_result?: string;
  positional_hint?: string;
  confidence_score?: number;
}

interface PageRecord {
  id: number;
  page_name: string;
  browser_url?: string;
}

interface PageObjectRecord {
  page_name: string;
  object_name: string;
  xpath: string;
  display_name: string;
  browser_url?: string;
  is_browser?: boolean;
}

interface TestStepsGridProps {
  selectedProject?: any;
  selectedModule?: any;
  testSteps: TestStep[];
  onTestStepsChange: (steps: TestStep[]) => void;
  readOnlyMode?: boolean;
  onAutoXPathRefresh?: (steps: TestStep[]) => Promise<void>;
  testCaseName?: string;
  testCaseId?: number;
  onReusableDesignSynced?: () => Promise<void> | void;
  showReusableDesignButton?: boolean;
}

export interface TestStepsGridRef {
  addNewStep: () => void;
  editStep: (stepId: number) => void;
  triggerXPathRefresh: (change?: {
    old_object_name?: string;
    object_name?: string;
    xpath?: string;
    page_name?: string;
  }) => void;
}

const ACTION_TYPES = [
  'OPEN_BROWSER',
  'CLICK',
  'DOUBLE_CLICK',
  'RIGHT_CLICK',
  'MOUSE_OVER',
  'CLICK_AND_SELECT',
  'CLICK_AND_TYPE',
  'CLEAR_AND_TYPE',
  'RADIO_BUTTON',
  'DRAG_AND_DROP',
  'SELECT_COUNT',
  'INCREMENT',
  'DECREMENT',
  'HANDLE_CHECKBOX',
  'SWITCH_TO_NEW_WINDOW',
  'SWITCH_TO_WINDOW_BY_INDEX',
  'SWITCH_TO_WINDOW_BY_URL',
  'SWITCH_TO_IFRAME',
  'CLOSE_EXTRA_WINDOWS',
  'NAVIGATE_TO_URL',
  'REFRESH_PAGE',
  'GO_BACK',
  'GO_FORWARD',
  'TYPE',
  'SELECT',
  'WAIT',
  'SMART_WAIT',
  'PRESS_KEY',
  'ASSERTION'
];

const LEGACY_TO_CURRENT_ACTION: Record<string, string> = {
  CLICK_AND_SELECT_DATE: 'CLICK_AND_SELECT',
  CLICK_QUICK_DATE: 'CLICK_AND_SELECT',
  CLICK_BUS_QUICK_DATE: 'CLICK_AND_SELECT',
  CLICK_AND_SELECT_AGE: 'CLICK_AND_SELECT',
  DOUBLECLICK: 'DOUBLE_CLICK',
  RIGHTCLICK: 'RIGHT_CLICK',
  MOUSEOVER: 'MOUSE_OVER',
  MOUSE_HOVER: 'MOUSE_OVER',
  HOVER: 'MOUSE_OVER',
  HOVER_MOUSE_OVER: 'MOUSE_OVER',
  CLEAR_TYPE: 'CLEAR_AND_TYPE',
  TYPE_AND_CLEAR: 'CLEAR_AND_TYPE',
  RADIO: 'RADIO_BUTTON',
  RADIOBUTTON: 'RADIO_BUTTON',
  HANDLE_RADIO: 'RADIO_BUTTON',
  DRAGDROP: 'DRAG_AND_DROP',
  'DRAG_&_DROP': 'DRAG_AND_DROP',
  SWITCH_FRAME: 'SWITCH_TO_IFRAME',
  SWITCH_TO_FRAME: 'SWITCH_TO_IFRAME',
  SWITCH_IFRAME: 'SWITCH_TO_IFRAME',
};

const normalizeActionType = (actionType?: string): string => {
  const raw = (actionType || 'CLICK').toUpperCase().trim().replace(/[\s\-/]+/g, '_');
  if (raw in LEGACY_TO_CURRENT_ACTION) return LEGACY_TO_CURRENT_ACTION[raw];
  if (ASSERTION_OPTIONS.includes(raw)) return raw;
  if (ACTION_TYPES.includes(raw)) return raw;
  return 'CLICK';
};

const normalizeAiActionType = (actionType?: string): string => {
  const raw = String(actionType || '').trim().toUpperCase();
  const aliases: Record<string, string> = {
    NAVIGATE: 'OPEN_BROWSER',
    GO_TO: 'OPEN_BROWSER',
    TYPE: 'CLICK_AND_TYPE',
    ENTER_TEXT: 'CLICK_AND_TYPE',
    INPUT: 'CLICK_AND_TYPE',
    SELECT: 'CLICK_AND_SELECT',
    VERIFY: 'VERIFY_VISIBLE',
    ASSERT: 'VERIFY_VISIBLE',
    SCROLL: 'SMART_WAIT',
    WAIT: 'SMART_WAIT',
  };

  return normalizeActionType(aliases[raw] || raw || 'CLICK');
};

const PRESS_KEY_OPTIONS = [
  'ENTER',
  'TAB',
  'SHIFT + TAB',
  'ESCAPE',
  'SPACE',
  'BACKSPACE',
  'DELETE',
  'CTRL + A',
  'CTRL + C',
  'CTRL + V',
  'CTRL + X',
  'CTRL + Z',
  'CTRL + Y',
  'ARROW_UP',
  'ARROW_DOWN',
  'ARROW_LEFT',
  'ARROW_RIGHT',
  'HOME',
  'END',
  'PAGE_UP',
  'PAGE_DOWN'
];

const ASSERTION_OPTIONS = [
  'VERIFY_EXISTS',
  'VERIFY_VISIBLE',
  'VERIFY_ENABLED',
  'VERIFY_TEXT',
  'VERIFY_INPUT_VALUE',
  'VERIFY_URL_CONTAINS',
  'VERIFY_PAGE_TITLE',
  'VERIFY_ATTRIBUTE'
];

const SECONDARY_ACTION_OPTIONS = ['', 'LOG_STEP', 'AUTO_GENERATE_VALUE', 'TAKE_SCREENSHOT'];

const isAssertionAction = (action?: string): boolean =>
  ASSERTION_OPTIONS.includes(String(action || '').trim());

const getSecondaryActionDisplayLabel = (secondaryAction?: string): string => {
  switch ((secondaryAction || '').toUpperCase().trim()) {
    case 'LOG_STEP':
      return 'Log Step';
    case 'AUTO_GENERATE_VALUE':
      return 'Auto-Generate Value';
    case 'TAKE_SCREENSHOT':
      return 'Take Screenshot';
    default:
      return 'None';
  }
};

const generateSmartAutoValue = (elementName?: string): string => {
  const normalized = String(elementName || '').toLowerCase().trim();
  const now = new Date();
  const stamp = `${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}${String(now.getHours()).padStart(2, '0')}${String(now.getMinutes()).padStart(2, '0')}${String(now.getSeconds()).padStart(2, '0')}`;
  const token = Math.random().toString(36).slice(2, 6);

  if (['email', 'e mail', 'mail id', 'email id'].some((keyword) => normalized.includes(keyword))) {
    return `autouser_${stamp}${token}@example.com`;
  }
  if (['username', 'user name', 'userid', 'user id', 'login id', 'login'].some((keyword) => normalized.includes(keyword))) {
    return `autouser_${stamp}${token}`;
  }
  if (['phone', 'mobile', 'contact number', 'phone number', 'mobile number'].some((keyword) => normalized.includes(keyword))) {
    return `9${Math.floor(100000000 + Math.random() * 900000000)}`;
  }
  if (['date', 'time'].some((keyword) => normalized.includes(keyword))) {
    return now.toISOString().slice(0, 19).replace('T', ' ');
  }
  return `Auto${stamp}${token}`;
};

const normalizePressKeyDisplay = (value?: string): string => (
  String(value || '')
    .trim()
    .replace(/_/g, ' ')
    .replace(/\s*\+\s*/g, ' + ')
    .replace(/\s+/g, ' ')
    .toUpperCase()
);

const getActionOptionLabel = (action: string, selectedKey?: string, currentActionType?: string): string => {
  if (action === 'ASSERTION') {
    const selectedAssertion = normalizeActionType(currentActionType);
    return isAssertionAction(selectedAssertion) ? `ASSERTION - ${selectedAssertion}` : 'ASSERTION';
  }
  if (isAssertionAction(action)) return `ASSERTION - ${action}`;
  if (action !== 'PRESS_KEY') return action;
  const normalizedKey = normalizePressKeyDisplay(selectedKey);
  return normalizedKey ? `PRESS_KEY - ${normalizedKey}` : 'PRESS_KEY';
};

const TestStepsGrid = forwardRef<TestStepsGridRef, TestStepsGridProps>(({ 
  selectedProject,
  selectedModule,
  testSteps,
  onTestStepsChange,
  readOnlyMode = false,
  onAutoXPathRefresh,
  testCaseName,
  testCaseId,
  onReusableDesignSynced,
  showReusableDesignButton = true,
}, ref) => {
  const [isAddingNewStep, setIsAddingNewStep] = useState(false);
  const [newStepData, setNewStepData] = useState({
    test_step_description: '',
    page: '',
    element_name: '',
    action_type: 'CLICK',
    assertion_type: '',
    secondary_action: '',
    secondary_value: '',
    xpath: '',
    values: ''
  });
  const [isReusableDesignOpen, setIsReusableDesignOpen] = useState(false);
  const [reusableDatasets, setReusableDatasets] = useState<DesignDatasetSummary[]>([]);
  const [hasReusableComposition, setHasReusableComposition] = useState(false);
  const [selectedReusableDatasetId, setSelectedReusableDatasetId] = useState<string>('');
  const [isUpdatingReusableDataset, setIsUpdatingReusableDataset] = useState(false);
  const [mappedExcelFileId, setMappedExcelFileId] = useState<number | null>(null);
  const [mappedExcelSheets, setMappedExcelSheets] = useState<string[]>([]);
  const [selectedMappedExcelSheet, setSelectedMappedExcelSheet] = useState('');
  const [isLoadingMappedExcelSheets, setIsLoadingMappedExcelSheets] = useState(false);
  const [isUpdatingMappedExcelSheet, setIsUpdatingMappedExcelSheet] = useState(false);
  const [activePressKeyPicker, setActivePressKeyPicker] = useState<string | number | null>(null);
  const [activeAssertionPicker, setActiveAssertionPicker] = useState<string | number | null>(null);
  const { toast } = useToast();
  const [isSuggestingStep, setIsSuggestingStep] = useState(false);

  const handleReorder = useCallback((newOrder: TestStep[]) => {
    const reordered = newOrder.map((s, i) => ({ ...s, step_no: i + 1 }));
    onTestStepsChange(reordered);
  }, [onTestStepsChange]);

  const suggestNextStep = useCallback(async () => {
    setIsSuggestingStep(true);
    try {
      const context = testSteps.slice(-3).map(s => ({
        step_no: s.step_no,
        description: s.test_step_description,
        action_type: s.action_type,
        element_name: s.element_name,
        page: s.page,
      }));
      const res = await fetch(buildApiUrl('/api/ai/suggest-next-step'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ previous_steps: context, testcase_name: testCaseName }),
      });
      if (!res.ok) throw new Error('AI suggestion failed');
      const data = await res.json();
      const suggestion = data.step;
      if (!suggestion) throw new Error('No suggestion returned');
      const newStep: TestStep = {
        id: Date.now(),
        tc_id: testCaseName || '',
        step_no: testSteps.length + 1,
        test_step_description: suggestion.description || suggestion.step_description || '',
        element_name: suggestion.element_name || '',
        action_type: suggestion.action_type || 'CLICK',
        xpath: suggestion.xpath || '',
        values: suggestion.test_data || suggestion.values || '',
        page: suggestion.page || '',
      };
      onTestStepsChange([...testSteps, newStep]);
      toast({ title: 'Step suggested', description: newStep.test_step_description });
    } catch (e: any) {
      toast({ title: 'Suggestion failed', description: e.message, variant: 'destructive' });
    } finally {
      setIsSuggestingStep(false);
    }
  }, [testSteps, testCaseName, onTestStepsChange, toast]);

  const applyObjectRenameAndXPathUpdate = (change?: {
    old_object_name?: string;
    object_name?: string;
    xpath?: string;
    page_name?: string;
  }) => {
    if (!change) return;

    const oldName = String(change.old_object_name || '').trim();
    const newName = String(change.object_name || '').trim();
    const newXPath = String(change.xpath || '').trim();
    const changedPage = String(change.page_name || '').trim();

    if (!newName && !newXPath) return;

    const updatedSteps = testSteps.map(step => {
      const stepPage = String(step.page || '').trim();
      const pageMatches = !changedPage || !stepPage || stepPage === changedPage;
      const nameMatches =
        (oldName && step.element_name === oldName) ||
        (!oldName && newName && step.element_name === newName);

      if (!pageMatches || !nameMatches) {
        return step;
      }

      const nextStep = { ...step };
      if (newName && nextStep.element_name !== newName) {
        nextStep.element_name = newName;
      }
      if (newXPath && nextStep.xpath !== newXPath) {
        nextStep.xpath = newXPath;
      }
      return nextStep;
    });

    const hasChanges = updatedSteps.some((step, idx) =>
      step.element_name !== testSteps[idx].element_name || step.xpath !== testSteps[idx].xpath
    );

    if (!hasChanges) return;

    onTestStepsChange(updatedSteps);

    if (onAutoXPathRefresh) {
      onAutoXPathRefresh(updatedSteps).catch(error => {
        console.error('❌ [Object Rename Sync] Failed to save updated steps:', error);
      });
    }
  };

  useImperativeHandle(ref, () => ({
    addNewStep: handleAddNewStep,
    editStep: () => {}, // Not needed anymore
    triggerXPathRefresh: (change) => {
      applyObjectRenameAndXPathUpdate(change);
      triggerRefresh();
    },
  }));

  const updateStep = (stepId: number, field: keyof TestStep, value: string | number) => {
    const updatedSteps = testSteps.map(step => {
      if (step.id === stepId) {
        const updatedValue = field === 'action_type' ? normalizeActionType(String(value)) : value;
        const updated = { ...step, [field]: updatedValue };

        // If page is changed, clear element_name and xpath to avoid confusion
        if (field === 'page') {
          updated.element_name = '';
          updated.xpath = '';
        }

        return updated;
      }
      return step;
    });
    onTestStepsChange(updatedSteps);
  };

  const handleActionTypeChange = (stepId: number, actionType: string) => {
    const normalizedAction = normalizeActionType(actionType);
    if (normalizedAction === 'ASSERTION') {
      setActiveAssertionPicker(`step-${stepId}`);
      setActivePressKeyPicker(null);
      return;
    }
    updateStep(stepId, 'action_type', normalizedAction);
    setActivePressKeyPicker(normalizedAction === 'PRESS_KEY' ? `step-${stepId}` : null);
    setActiveAssertionPicker(isAssertionAction(normalizedAction) ? `step-${stepId}` : null);
  };

  const reopenPressKeyPicker = (pickerId: string | number, actionType?: string) => {
    if (normalizeActionType(actionType) === 'PRESS_KEY') {
      setActivePressKeyPicker(pickerId);
    }
  };

  const reopenAssertionPicker = (pickerId: string | number, actionType?: string) => {
    if (isAssertionAction(normalizeActionType(actionType))) {
      setActiveAssertionPicker(pickerId);
    }
  };

  const handlePressKeySelection = (stepId: number, keyValue: string) => {
    updateStepMultiple(stepId, {
      action_type: 'PRESS_KEY',
      values: keyValue
    });
    setActivePressKeyPicker(null);
    setActiveAssertionPicker(null);
  };

  const handleAssertionSelection = (stepId: number, assertionAction: string) => {
    updateStep(stepId, 'action_type', assertionAction);
    setActiveAssertionPicker(null);
    setActivePressKeyPicker(null);
  };

  // New function to update multiple fields at once
  const updateStepMultiple = (stepId: number, updates: Partial<TestStep>) => {
    const updatedSteps = testSteps.map(step => {
      if (step.id === stepId) {
        const updated = { ...step, ...updates };
        return updated;
      }
      return step;
    });
    onTestStepsChange(updatedSteps);
  };

  const deleteStep = (stepId: number) => {
    const updatedSteps = testSteps.filter(step => step.id !== stepId);
    // Reorder step numbers
    const reorderedSteps = updatedSteps.map((step, index) => ({
      ...step,
      step_no: index + 1
    }));
    onTestStepsChange(reorderedSteps);
    toast({
      title: "Step Deleted",
      description: "Test step has been removed successfully",
    });
  };

  const moveStepUp = (index: number) => {
    if (index === 0) return;
    
    const updatedSteps = [...testSteps];
    [updatedSteps[index - 1], updatedSteps[index]] = [updatedSteps[index], updatedSteps[index - 1]];
    
    // Reorder step numbers
    const reorderedSteps = updatedSteps.map((step, idx) => ({
      ...step,
      step_no: idx + 1
    }));
    
    onTestStepsChange(reorderedSteps);
  };

  const moveStepDown = (index: number) => {
    if (index === testSteps.length - 1) return;
    
    const updatedSteps = [...testSteps];
    [updatedSteps[index], updatedSteps[index + 1]] = [updatedSteps[index + 1], updatedSteps[index]];
    
    // Reorder step numbers
    const reorderedSteps = updatedSteps.map((step, idx) => ({
      ...step,
      step_no: idx + 1
    }));
    
    onTestStepsChange(reorderedSteps);
  };

  const insertStepAfter = (afterIndex: number) => {
    const newStep: TestStep = {
      id: Date.now() + Math.random(),
      tc_id: 'TC001',
      step_no: afterIndex + 2,
      test_step_description: '',
      page: '',
      element_name: '',
      action_type: 'CLICK',
      xpath: '',
      values: ''
    };
    
    const updatedSteps = [...testSteps];
    updatedSteps.splice(afterIndex + 1, 0, newStep);
    
    // Reorder step numbers
    const reorderedSteps = updatedSteps.map((step, index) => ({
      ...step,
      step_no: index + 1
    }));
    
    onTestStepsChange(reorderedSteps);
  };



  const handleAddNewStep = () => {
    if (readOnlyMode) {
      toast({
        title: "Read-Only Mode",
        description: "Cannot add steps in read-only mode",
        variant: "destructive"
      });
      return;
    }
    
    if (isAddingNewStep) {
      toast({
        title: "Info",
        description: "Please complete the current step before adding a new one",
        variant: "default"
      });
      return;
    }
    
    setIsAddingNewStep(true);
    setNewStepData({
      test_step_description: '',
      page: '',
      element_name: '',
      action_type: 'CLICK',
      assertion_type: '',
      secondary_action: '',
      secondary_value: '',
      xpath: '',
      values: ''
    });
  };

  const handleSaveNewStep = () => {
    if (!newStepData.test_step_description.trim()) {
      toast({
        title: "Error",
        description: "Test step description is required",
        variant: "destructive"
      });
      return;
    }

    const newStep: TestStep = {
      id: Date.now() + Math.random(),
      tc_id: 'TC001',
      step_no: testSteps.length + 1,
      ...newStepData
    };

    const updatedSteps = [...testSteps, newStep];
    onTestStepsChange(updatedSteps);
    setIsAddingNewStep(false);
    setNewStepData({
      test_step_description: '',
      page: '',
      element_name: '',
      action_type: 'CLICK',
      assertion_type: '',
      secondary_action: '',
      secondary_value: '',
      xpath: '',
      values: ''
    });
    
    toast({
      title: "Step Added",
      description: "New test step has been added successfully",
    });
  };

  const handleCancelNewStep = () => {
    setIsAddingNewStep(false);
    setNewStepData({
      test_step_description: '',
      page: '',
      element_name: '',
      action_type: 'CLICK',
      assertion_type: '',
      secondary_action: '',
      secondary_value: '',
      xpath: '',
      values: ''
    });
  };

  const updateNewStepData = (field: string, value: string) => {
    setNewStepData(prev => {
      const normalizedValue = field === 'action_type' ? normalizeActionType(value) : value;
      const updated = { ...prev, [field]: normalizedValue };

      // If page is changed, clear element_name and xpath to avoid confusion
      if (field === 'page') {
        updated.element_name = '';
        updated.xpath = '';
      }

      return updated;
    });
  };

  const handleNewStepActionTypeChange = (actionType: string) => {
    const normalizedAction = normalizeActionType(actionType);
    if (normalizedAction === 'ASSERTION') {
      setActiveAssertionPicker('new');
      setActivePressKeyPicker(null);
      return;
    }
    updateNewStepData('action_type', normalizedAction);
    setActivePressKeyPicker(normalizedAction === 'PRESS_KEY' ? 'new' : null);
    setActiveAssertionPicker(isAssertionAction(normalizedAction) ? 'new' : null);
  };

  const handleNewStepPressKeySelection = (keyValue: string) => {
    setNewStepData(prev => ({
      ...prev,
      action_type: 'PRESS_KEY',
      values: keyValue
    }));
    setActivePressKeyPicker(null);
    setActiveAssertionPicker(null);
  };

  const handleNewStepAssertionSelection = (assertionAction: string) => {
    setNewStepData(prev => ({
      ...prev,
      action_type: assertionAction
    }));
    setActiveAssertionPicker(null);
    setActivePressKeyPicker(null);
  };

  // Page dropdown data
  const [pages, setPages] = useState<PageRecord[]>([]);
  const [loadingPages, setLoadingPages] = useState<boolean>(false);
  
  // Page objects data for dropdowns
  const [pageObjects, setPageObjects] = useState<{
    all_objects: PageObjectRecord[];
    pages_data: Record<string, Array<{
      object_name: string;
      xpath: string;
      browser_url?: string;
      is_browser?: boolean;
    }>>;
  }>({ all_objects: [], pages_data: {} });
  const [loadingPageObjects, setLoadingPageObjects] = useState<boolean>(false);
  const [generatingValueTarget, setGeneratingValueTarget] = useState<string | number | null>(null);
  const [openSecondaryLogEditor, setOpenSecondaryLogEditor] = useState<string | number | null>(null);
  const [secondaryLogDraft, setSecondaryLogDraft] = useState('');

  useEffect(() => {
    const loadPages = async () => {
      try {
        setLoadingPages(true);
        const res = await fetch(buildApiUrl('/api/page-names'));
        const data = await res.json();
        if (!res.ok) throw new Error(data?.error || 'Failed to load pages');
        setPages(data || []);
      } catch (e) {
        console.error('Load pages error:', e);
      } finally {
        setLoadingPages(false);
      }
    };
    
    const loadPageObjects = async () => {
      try {
        setLoadingPageObjects(true);
        const res = await fetch(buildApiUrl('/api/page-objects/dropdown'));
        const data = await res.json();
        if (!res.ok) throw new Error(data?.error || 'Failed to load page objects');
        
        setPageObjects(data || { all_objects: [], pages_data: {} });
      } catch (e) {
        console.error('Load page objects error:', e);
      } finally {
        setLoadingPageObjects(false);
      }
    };
    
    loadPages();
    loadPageObjects();
  }, []);

  const refetchReusableDatasetSummary = async () => {
    if (!testCaseId) {
      setReusableDatasets([]);
      setHasReusableComposition(false);
      setSelectedReusableDatasetId('');
      return;
    }

    try {
      const [composition, datasetList] = await Promise.all([
        reusableDesignService.getTestcaseComposition(testCaseId),
        reusableDesignService.listDatasets(selectedProject?.id),
      ]);

      const compositionItems = composition.items || [];
      setHasReusableComposition(compositionItems.length > 0);
      setReusableDatasets(datasetList);

      const datasetIds = compositionItems
        .map((item) => Number(item.dataset_id ?? item.effective_dataset_id ?? 0))
        .filter((datasetId) => datasetId > 0);

      if (datasetIds.length > 0 && datasetIds.every((datasetId) => datasetId === datasetIds[0])) {
        setSelectedReusableDatasetId(String(datasetIds[0]));
      } else {
        setSelectedReusableDatasetId('');
      }
    } catch (error) {
      console.error('[FETCH_REUSABLE_DATASETS] Failed to fetch reusable dataset summary:', error);
      setReusableDatasets([]);
      setHasReusableComposition(false);
      setSelectedReusableDatasetId('');
    }
  };

  const refetchMappedExcelSheets = async () => {
    if (!testCaseName) {
      setMappedExcelFileId(null);
      setMappedExcelSheets([]);
      setSelectedMappedExcelSheet('');
      return;
    }

    setIsLoadingMappedExcelSheets(true);
    try {
      const encodedName = encodeURIComponent(testCaseName);
      const testcaseQuery = typeof testCaseId === 'number'
        ? `?testcaseId=${encodeURIComponent(String(testCaseId))}`
        : '';
      const response = await fetch(buildApiUrl(`/api/testcases/${encodedName}/mapped-excel${testcaseQuery}`));
      if (!response.ok) {
        throw new Error('Failed to fetch mapped Excel sheets');
      }

      const payload = await response.json();
      const availableSheets = Array.isArray(payload?.availableSheets)
        ? payload.availableSheets
            .map((sheet: unknown) => String(sheet || '').trim())
            .filter((sheet: string) => sheet.length > 0)
        : [];
      const fileId = Number(payload?.excelFileId || 0);

      if (!payload?.found || availableSheets.length === 0 || !Number.isFinite(fileId) || fileId <= 0) {
        setMappedExcelFileId(null);
        setMappedExcelSheets([]);
        setSelectedMappedExcelSheet('');
        return;
      }

      const mappedSheet = String(payload?.excelSheetName || '').trim();
      const resolvedSheet = mappedSheet && availableSheets.includes(mappedSheet) ? mappedSheet : availableSheets[0];

      setMappedExcelFileId(fileId);
      setMappedExcelSheets(availableSheets);
      setSelectedMappedExcelSheet(resolvedSheet);
    } catch (error) {
      console.error('[FETCH_MAPPED_EXCEL_SHEETS] Failed to fetch mapped Excel sheets:', error);
      setMappedExcelFileId(null);
      setMappedExcelSheets([]);
      setSelectedMappedExcelSheet('');
    } finally {
      setIsLoadingMappedExcelSheets(false);
    }
  };

  const handleMappedExcelSheetSelectionChange = async (sheetName: string) => {
    if (!testCaseName || !sheetName || !mappedExcelFileId) {
      return;
    }

    const previousSheet = selectedMappedExcelSheet;
    setSelectedMappedExcelSheet(sheetName);
    setIsUpdatingMappedExcelSheet(true);

    try {
      const parseResponse = await fetch(
        buildApiUrl(`/api/excel-files/${mappedExcelFileId}/parse?sheet_name=${encodeURIComponent(sheetName)}`)
      );
      const parsePayload = await parseResponse.json().catch(() => ({}));
      if (!parseResponse.ok) {
        throw new Error(parsePayload?.error || 'Could not parse selected Excel sheet');
      }
      const parsedDataSets = Number(parsePayload?.data_sets);
      if (Number.isNaN(parsedDataSets) || parsedDataSets <= 0) {
        throw new Error('Selected sheet does not contain mappable dataset values');
      }
      const dataSets = parsedDataSets;

      const encodedName = encodeURIComponent(testCaseName);
      const updateResponse = await fetch(buildApiUrl(`/api/testcases/${encodedName}/mapped-excel`), {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          testcaseId: testCaseId,
          excelFileId: mappedExcelFileId,
          sheetName,
          dataSets,
        }),
      });

      if (!updateResponse.ok) {
        const errorPayload = await updateResponse.json().catch(() => ({}));
        throw new Error(errorPayload?.error || 'Failed to update mapped Excel sheet');
      }

      toast({
        title: 'Excel Sheet Updated',
        description: `"${sheetName}" is now mapped for ${testCaseName}.`,
      });

      await refetchMappedExcelSheets();
      await onReusableDesignSynced?.();
    } catch (error) {
      console.error('[MAPPED_EXCEL_SHEET_SELECT] Failed to update mapped Excel sheet:', error);
      setSelectedMappedExcelSheet(previousSheet);
      toast({
        title: 'Update Failed',
        description: error instanceof Error ? error.message : 'Could not update the mapped Excel sheet',
        variant: 'destructive',
      });
    } finally {
      setIsUpdatingMappedExcelSheet(false);
    }
  };

  const handleReusableDesignSaved = async () => {
    if (onReusableDesignSynced) {
      await onReusableDesignSynced();
    }
    await refetchReusableDatasetSummary();
    await refetchMappedExcelSheets();
  };

  const handleReusableDatasetSelectionChange = async (value: string) => {
    if (!testCaseId) {
      return;
    }

    const datasetId = Number(value);
    if (Number.isNaN(datasetId) || datasetId <= 0) {
      return;
    }

    const previousValue = selectedReusableDatasetId;
    setSelectedReusableDatasetId(value);
    setIsUpdatingReusableDataset(true);

    try {
      const composition = await reusableDesignService.getTestcaseComposition(testCaseId);
      if (!composition.items?.length) {
        throw new Error('No reusable modules are mapped to this test case yet');
      }

      const selectedDataset = reusableDatasets.find((dataset) => dataset.id === datasetId);
      const updatedItems = composition.items.map((item) => ({
        ...item,
        dataset_id: datasetId,
      }));

      await reusableDesignService.saveTestcaseComposition(testCaseId, updatedItems);
      await handleReusableDesignSaved();

      toast({
        title: 'Reusable Dataset Updated',
        description: `"${selectedDataset?.dataset_name || 'Selected dataset'}" is now synced to this test case's executable steps.`,
      });
    } catch (error) {
      console.error('[REUSABLE_DATASET_SELECT] Failed to update reusable dataset:', error);
      setSelectedReusableDatasetId(previousValue);
      toast({
        title: 'Update Failed',
        description: error instanceof Error ? error.message : 'Could not update the reusable dataset',
        variant: 'destructive',
      });
    } finally {
      setIsUpdatingReusableDataset(false);
    }
  };

  useEffect(() => {
    void refetchReusableDatasetSummary();
    void refetchMappedExcelSheets();
  }, [testCaseName, testCaseId]);

  // AUTO-REFRESH XPATH HOOK
  const { triggerRefresh } = useAutoXPathRefresh(
    testSteps,
    pageObjects.all_objects,
    onTestStepsChange,
    (notification) => {
      // Show toast notification to user
      toast({
        title: "✅ XPath Auto-Updated",
        description: `${notification.object_name} on ${notification.page_name} was updated. Step(s) ${notification.affected_steps.join(', ')} refreshed automatically.`,
        duration: 5000,
      });

    },
    onAutoXPathRefresh
  );

  // Helper function to get objects for selected page
  const getObjectsForPage = (pageName: string) => {
    return pageObjects.pages_data[pageName] || [];
  };

  const findSelectedObject = (elementName: string, currentPage?: string): PageObjectRecord | undefined => {
    if (currentPage) {
      return pageObjects.all_objects.find(obj =>
        obj.object_name === elementName && obj.page_name === currentPage
      );
    }
    return pageObjects.all_objects.find(obj => obj.object_name === elementName);
  };

  // Helper function to check if an element name exists in available options
  const isElementNameValid = (elementName: string, pageName?: string) => {
    if (!elementName) return false;
    
    if (pageName) {
      // Check if element exists in the specific page
      const pageObjectsForPage = getObjectsForPage(pageName);
      return pageObjectsForPage.some(obj => obj.object_name === elementName);
    } else {
      // Check if element exists in all objects
      return pageObjects.all_objects.some(obj => obj.object_name === elementName);
    }
  };

  // Helper function to handle element selection and auto-populate xpath
  const handleElementSelection = (elementName: string, isNewStep: boolean = false, stepId?: number, currentPage?: string) => {
    const selectedObject = findSelectedObject(elementName, currentPage);
    
    
    if (selectedObject) {
      const isBrowserObject = !!selectedObject.is_browser || selectedObject.object_name === 'BROWSER';
      if (isNewStep) {
        // Update new step data
        setNewStepData(prev => ({
          ...prev,
          element_name: elementName,
          xpath: isBrowserObject ? '' : selectedObject.xpath,
          action_type: isBrowserObject ? 'OPEN_BROWSER' : prev.action_type,
          page: selectedObject.page_name,
          values: isBrowserObject ? (selectedObject.browser_url || '') : prev.values,
        }));
      } else if (stepId) {
        // Update existing step - use single update to avoid race conditions
        const currentStep = testSteps.find(s => s.id === stepId);
        const updates: Partial<TestStep> = {
          element_name: elementName,
          xpath: isBrowserObject ? '' : selectedObject.xpath,
          action_type: isBrowserObject ? 'OPEN_BROWSER' : (currentStep?.action_type || 'CLICK'),
        };
        
        // Only update page if it's not already set
        if (!currentStep?.page) {
          updates.page = selectedObject.page_name;
        }
        if (isBrowserObject) {
          updates.values = selectedObject.browser_url;
        }
        
        updateStepMultiple(stepId, updates);
      }
    } else {
      // Manual entry - just update element name
      if (isNewStep) {
        setNewStepData(prev => ({
          ...prev,
          element_name: elementName
        }));
      } else if (stepId) {
        updateStep(stepId, 'element_name', elementName);
      }
    }
  };

  const generateValueForStep = async (
    target: string | number,
    context: Pick<TestStep, 'element_name' | 'test_step_description' | 'action_type' | 'page'>,
    isNewStep: boolean = false,
    writeValueToStep: boolean = true,
  ): Promise<string | null> => {
    try {
      setGeneratingValueTarget(target);
      const res = await fetch(buildApiUrl('/api/ai/generate-test-value'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          element_name: context.element_name || '',
          test_step_description: context.test_step_description || '',
          action_type: context.action_type || '',
          page: context.page || '',
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.error || 'Failed to generate value');
      }

      const generatedValue = String(data?.value || '').trim();
      if (!generatedValue) {
        const fallbackValue = generateSmartAutoValue(context.element_name);
        if (writeValueToStep) {
          if (isNewStep) {
            updateNewStepData('values', fallbackValue);
          } else if (typeof target === 'number') {
            updateStep(target, 'values', fallbackValue);
          }
        }
        toast({
          title: 'AI Fallback Used',
          description: 'Used a generated fallback value because AI returned empty output.',
        });
        return fallbackValue;
      }

      if (writeValueToStep) {
        if (isNewStep) {
          updateNewStepData('values', generatedValue);
        } else if (typeof target === 'number') {
          updateStep(target, 'values', generatedValue);
        }
      }

      toast({
        title: 'AI Value Generated',
        description: `Filled value using ${data?.model || 'the configured AI model'}.`,
      });
      return generatedValue;
    } catch (error) {
      console.error('AI value generation failed:', error);
      toast({
        title: 'AI Generation Failed',
        description: error instanceof Error ? error.message : 'Unable to generate a value',
        variant: 'destructive',
      });
      return null;
    } finally {
      setGeneratingValueTarget(null);
    }
  };

  const applyNewStepSecondaryAction = async (nextAction: string) => {
    if (nextAction === 'AUTO_GENERATE_VALUE') {
      setNewStepData(prev => ({
        ...prev,
        secondary_action: 'AUTO_GENERATE_VALUE',
        secondary_value: '',
      }));
      await generateValueForStep('new', newStepData, true);
      return;
    }

    setNewStepData(prev => ({
      ...prev,
      secondary_action: nextAction,
      secondary_value: nextAction === 'TAKE_SCREENSHOT' ? '' : prev.secondary_value,
    }));

    if (nextAction === 'LOG_STEP') {
      setSecondaryLogDraft(newStepData.secondary_value || '');
      setOpenSecondaryLogEditor('new');
    }
  };

  const applyRowSecondaryAction = async (step: TestStep, nextAction: string) => {
    if (nextAction === 'AUTO_GENERATE_VALUE') {
      const generatedValue = await generateValueForStep(step.id, step, false, false);
      updateStepMultiple(step.id, {
        secondary_action: 'AUTO_GENERATE_VALUE',
        secondary_value: '',
        ...(generatedValue ? { values: generatedValue } : {}),
      });
      return;
    }

    updateStepMultiple(step.id, {
      secondary_action: nextAction,
      secondary_value: nextAction === 'TAKE_SCREENSHOT' ? '' : (step.secondary_value || ''),
    });

    if (nextAction === 'LOG_STEP') {
      setSecondaryLogDraft(step.secondary_value || '');
      setOpenSecondaryLogEditor(step.id);
    }
  };

  return (
    <>
    <Card className="bg-white backdrop-blur-sm border-gray-200">
      <CardHeader>
        <CardTitle className="text-lg text-gray-900 flex items-center justify-between">
          <span>Test Steps Grid ({testSteps.length} steps)</span>
          <div className="flex items-center space-x-2">
            {!readOnlyMode && (
              <>
                {showReusableDesignButton && testCaseId && testCaseName && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setIsReusableDesignOpen(true)}
                    className="border-blue-200 text-blue-700 hover:bg-blue-50"
                  >
                    <Layers3 className="w-4 h-4 mr-2" />
                    Reusable Design
                  </Button>
                )}
                {showReusableDesignButton && mappedExcelSheets.length > 1 && (
                  <>
                    <select
                      value={selectedMappedExcelSheet}
                      onChange={(e) => {
                        void handleMappedExcelSheetSelectionChange(e.target.value);
                      }}
                      disabled={isLoadingMappedExcelSheets || isUpdatingMappedExcelSheet}
                      className="px-3 py-1.5 text-sm border border-sky-300 rounded-md bg-sky-50 text-sky-800 w-56 disabled:text-sky-400 disabled:bg-sky-100"
                      title="Select which mapped Excel sheet should be used for this test case"
                    >
                      <option value="" disabled>
                        {isLoadingMappedExcelSheets ? 'Loading sheets...' : 'Select Excel Sheet'}
                      </option>
                      {mappedExcelSheets.map((sheetName) => (
                        <option key={sheetName} value={sheetName}>
                          {sheetName}
                        </option>
                      ))}
                    </select>
                    {(isLoadingMappedExcelSheets || isUpdatingMappedExcelSheet) && (
                      <RefreshCw className="w-4 h-4 text-sky-600 animate-spin" />
                    )}
                  </>
                )}
                {showReusableDesignButton && mappedExcelSheets.length <= 1 && hasReusableComposition && reusableDatasets.length > 1 && (
                  <>
                    <select
                      value={selectedReusableDatasetId}
                      onChange={(e) => {
                        void handleReusableDatasetSelectionChange(e.target.value);
                      }}
                      disabled={isUpdatingReusableDataset}
                      className="px-3 py-1.5 text-sm border border-amber-300 rounded-md bg-amber-50 text-amber-800 w-56 disabled:text-amber-400 disabled:bg-amber-100"
                      title="Select which reusable dataset should be synced for execution"
                    >
                      <option value="" disabled>
                        Select Dataset
                      </option>
                      {reusableDatasets.map((dataset) => (
                        <option key={dataset.id} value={String(dataset.id)}>
                          {dataset.dataset_name}
                        </option>
                      ))}
                    </select>
                    {isUpdatingReusableDataset && (
                      <RefreshCw className="w-4 h-4 text-amber-600 animate-spin" />
                    )}
                  </>
                )}
              </>
            )}
            {readOnlyMode && (
              <Badge variant="outline" className="bg-orange-50 border-orange-200 text-orange-700">
                📖 Read-Only Mode
              </Badge>
            )}
          </div>
        </CardTitle>
        {readOnlyMode && (
          <p className="text-sm text-orange-600 mt-1">
            Test steps cannot be modified in read-only mode. Use the main development workflow to create and edit steps.
          </p>
        )}
      </CardHeader>
      <CardContent>
        {testSteps.length === 0 ? (
          <div className="text-center py-12">
            <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <PlusCircle className="w-8 h-8 text-gray-400" />
            </div>
            <h3 className="text-lg font-semibold text-gray-700 mb-2">No Test Steps</h3>
            <p className="text-gray-500 mb-4">
              {readOnlyMode
                ? "No test steps are available for this test case. Test steps are read-only in this view."
                : "Start by adding your first test step using the Add Step button"
              }
            </p>
          </div>
        ) : (
          <>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse border border-gray-200">
              <thead>
                <tr className="bg-gray-50">
                  {!readOnlyMode && (
                    <th className="border border-gray-200 px-2 py-3 text-center text-sm font-medium text-gray-700 w-10">
                      <span className="sr-only">Reorder</span>
                    </th>
                  )}
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 w-16">
                    Step #
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 min-w-[200px]">
                    Description
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 w-40">
                    Page
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 w-32">
                    Element Name
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 w-40">
                    Action Type
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 w-32">
                    Values
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-left text-sm font-medium text-gray-700 min-w-[200px]">
                    XPath
                  </th>
                  <th className="border border-gray-200 px-4 py-3 text-center text-sm font-medium text-gray-700 w-40">
                    Actions
                  </th>
                </tr>
              </thead>
              <Reorder.Group as="tbody" axis="y" values={testSteps} onReorder={handleReorder}>
                {/* New Step Input Row */}
                {isAddingNewStep && !readOnlyMode && (
                  <tr className="bg-blue-50 border-2 border-blue-200">
                    <td className="border border-gray-200 px-2 py-3" />

                    {/* Step Number */}
                    <td className="border border-gray-200 px-4 py-3 text-center">
                      <div className="w-8 h-8 bg-green-500 rounded-full flex items-center justify-center text-white font-bold text-sm mx-auto">
                        {testSteps.length + 1}
                      </div>
                    </td>

                    {/* Description */}
                    <td className="border border-gray-200 px-4 py-3">
                      <Textarea
                        value={newStepData.test_step_description}
                        onChange={(e) => updateNewStepData('test_step_description', e.target.value)}
                        placeholder="Describe what this step does... *"
                        className="w-full min-h-[60px] border-blue-300 focus:border-blue-500"
                        rows={2}
                        autoFocus
                      />
                    </td>

                    {/* Page */}
                    <td className="border border-gray-200 px-4 py-3">
                      <select
                        value={newStepData.page}
                        onChange={(e) => updateNewStepData('page', e.target.value)}
                        className="w-full px-3 py-2 border border-blue-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
                      >
                        <option value="">Select Page</option>
                        {pages.map(p => (
                          <option key={p.id} value={p.page_name}>{p.page_name}</option>
                        ))}
                      </select>
                    </td>

                    {/* Element Name */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="space-y-2">
                        <select
                          value={newStepData.element_name && isElementNameValid(newStepData.element_name, newStepData.page) ? newStepData.element_name : ''}
                          onChange={(e) => {
                            const selectedValue = e.target.value;
                            if (selectedValue === '__manual__') {
                              // Switch to manual entry mode
                              updateNewStepData('element_name', '');
                            } else {
                              handleElementSelection(selectedValue, true);
                            }
                          }}
                          className="w-full px-3 py-2 border border-blue-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
                        >
                          <option value="">{loadingPageObjects ? 'Loading elements...' : 'Select Element'}</option>
                          {!loadingPageObjects && newStepData.page && getObjectsForPage(newStepData.page).map((obj, index) => (
                            <option key={`${newStepData.page}-${obj.object_name}-${index}`} value={obj.object_name}>
                              {obj.object_name}
                            </option>
                          ))}
                          {!loadingPageObjects && !newStepData.page && pageObjects.all_objects.map((obj, index) => (
                            <option key={`${obj.page_name}-${obj.object_name}-${index}`} value={obj.object_name}>
                              {obj.display_name}
                            </option>
                          ))}
                          
                        </select>
                        
                        {/* Always show manual input field for full freedom */}
                        <div className="relative">
                          <Input
                            value={newStepData.element_name}
                            onChange={(e) => updateNewStepData('element_name', e.target.value)}
                            placeholder="Type any element name (full freedom to write custom names)"
                            className="w-full text-sm border-blue-300 focus:border-blue-500"
                            autoFocus={!newStepData.element_name}
                          />
                          
                        </div>
                      </div>
                    </td>

                    {/* Action Type */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="relative">
                        <select
                          value={isAssertionAction(normalizeActionType(newStepData.action_type)) ? 'ASSERTION' : normalizeActionType(newStepData.action_type)}
                          onChange={(e) => handleNewStepActionTypeChange(e.target.value)}
                          onClick={() => {
                            reopenPressKeyPicker('new', newStepData.action_type);
                            reopenAssertionPicker('new', newStepData.action_type);
                          }}
                          onFocus={() => {
                            reopenPressKeyPicker('new', newStepData.action_type);
                            reopenAssertionPicker('new', newStepData.action_type);
                          }}
                          className="w-full px-3 py-2 border border-blue-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500 text-sm"
                        >
                          {ACTION_TYPES.map(action => (
                            <option key={action} value={action}>{getActionOptionLabel(action, newStepData.values, newStepData.action_type)}</option>
                          ))}
                        </select>
                        {normalizeActionType(newStepData.action_type) === 'PRESS_KEY' && activePressKeyPicker === 'new' && (
                          <div className="absolute left-full bottom-0 z-20 ml-2 w-48 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
                            <div className="grid gap-1">
                              {PRESS_KEY_OPTIONS.map(keyOption => (
                                <button
                                  key={keyOption}
                                  type="button"
                                  onClick={() => handleNewStepPressKeySelection(keyOption)}
                                  className="rounded px-2 py-1 text-left text-xs text-gray-700 hover:bg-blue-50 hover:text-blue-700"
                                >
                                  {keyOption}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        {activeAssertionPicker === 'new' && (
                          <div className="absolute left-full bottom-0 z-20 ml-2 w-56 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
                            <div className="grid gap-1">
                              {ASSERTION_OPTIONS.map(assertionOption => (
                                <button
                                  key={assertionOption}
                                  type="button"
                                  onClick={() => handleNewStepAssertionSelection(assertionOption)}
                                  className="rounded px-2 py-1 text-left text-xs text-gray-700 hover:bg-amber-50 hover:text-amber-700"
                                >
                                  {assertionOption}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        <select
                          value={newStepData.secondary_action || ''}
                          onChange={(e) => { void applyNewStepSecondaryAction(e.target.value); }}
                          className="mt-2 w-full px-3 py-2 border border-rose-300 rounded-md focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm"
                        >
                          {SECONDARY_ACTION_OPTIONS.map((action) => (
                            <option key={action || 'none'} value={action}>
                              {getSecondaryActionDisplayLabel(action)}
                            </option>
                          ))}
                        </select>
                        {newStepData.secondary_action === 'LOG_STEP' && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="mt-2 border-rose-200 text-rose-700 hover:bg-rose-50"
                            onClick={() => {
                              setSecondaryLogDraft(newStepData.secondary_value || '');
                              setOpenSecondaryLogEditor('new');
                            }}
                          >
                            {newStepData.secondary_value ? 'Edit Log' : 'Add Log'}
                          </Button>
                        )}
                        {newStepData.secondary_action && (
                          <div className="mt-1 text-xs font-medium text-rose-700">
                            {generatingValueTarget === 'new' && newStepData.secondary_action === 'AUTO_GENERATE_VALUE'
                              ? 'Generating AI value into the Values box...'
                              : newStepData.secondary_action === 'LOG_STEP'
                              ? (newStepData.secondary_value || 'No log message saved yet')
                              : newStepData.secondary_action === 'AUTO_GENERATE_VALUE'
                                ? 'Uses the element name and step description to write a value into the Values box'
                                : 'Screenshot will be captured after the main action'}
                          </div>
                        )}
                      </div>
                    </td>

                    {/* Values */}
                    <td className="border border-gray-200 px-4 py-3">
                      <Input
                        value={newStepData.values}
                        onChange={(e) => updateNewStepData('values', e.target.value)}
                        placeholder="Input values"
                        className="w-full border-blue-300 focus:border-blue-500"
                      />
                    </td>

                    {/* XPath */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="relative">
                        <Input
                          value={newStepData.xpath}
                          onChange={(e) => updateNewStepData('xpath', e.target.value)}
                          placeholder="Element XPath (auto-populated when element selected)"
                          className="w-full font-mono text-xs border-blue-300 focus:border-blue-500"
                        />
                        {newStepData.xpath && pageObjects.all_objects.find(obj => 
                          obj.object_name === newStepData.element_name && obj.xpath === newStepData.xpath
                        ) && (
                          <div className="absolute right-2 top-2 text-green-500 text-xs">
                            ✓ Auto
                          </div>
                        )}
                      </div>
                    </td>

                    {/* Actions */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="flex items-center justify-center space-x-1">
                        <Button
                          size="sm"
                          onClick={handleSaveNewStep}
                          className="bg-green-500 hover:bg-green-600 h-8 w-8 p-0"
                        >
                          <Save className="w-3 h-3" />
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={handleCancelNewStep}
                          className="h-8 w-8 p-0 border-red-200 text-red-600"
                        >
                          <X className="w-3 h-3" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                )}

                {testSteps.map((step, index) => (
                  <Reorder.Item as="tr" key={step.id} value={step} className="hover:bg-muted/20">
                    {/* Drag Handle */}
                    {!readOnlyMode && (
                      <td className="border border-border/30 px-2 py-3 cursor-grab active:cursor-grabbing text-center">
                        <GripVertical className="h-4 w-4 text-muted-foreground mx-auto" />
                      </td>
                    )}

                    {/* Step Number */}
                    <td className="border border-border/30 px-4 py-3 text-center">
                      <div className="w-8 h-8 bg-primary rounded-full flex items-center justify-center text-primary-foreground font-bold text-sm mx-auto">
                        {step.step_no}
                      </div>
                    </td>

                    {/* Description */}
                    <td className="border border-gray-200 px-4 py-3">
                      <Textarea
                        value={step.test_step_description || ''}
                        onChange={(e) => !readOnlyMode && updateStep(step.id, 'test_step_description', e.target.value)}
                        placeholder="Describe what this step does..."
                        className={`w-full min-h-[60px] ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                        rows={2}
                        disabled={readOnlyMode}
                      />
                    </td>

                    {/* Page */}
                    <td className="border border-gray-200 px-4 py-3">
                      <select
                        value={step.page || ''}
                        onChange={(e) => !readOnlyMode && updateStep(step.id, 'page', e.target.value)}
                        className={`w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-purple-500 text-sm ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                        disabled={readOnlyMode}
                      >
                        <option value="">Select Page</option>
                        {pages.map(p => (
                          <option key={p.id} value={p.page_name}>{p.page_name}</option>
                        ))}
                      </select>
                    </td>

                    {/* Element Name */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="space-y-2">
                        <select
                          value={step.element_name && isElementNameValid(step.element_name, step.page) ? step.element_name : ''}
                          onChange={(e) => {
                            if (!readOnlyMode) {
                              const selectedValue = e.target.value;
                              if (selectedValue === '__manual__') {
                                // Switch to manual entry mode
                                updateStep(step.id, 'element_name', '');
                              } else {
                                handleElementSelection(selectedValue, false, step.id, step.page);
                              }
                            }
                          }}
                          className={`w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-purple-500 text-sm ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                          disabled={readOnlyMode || loadingPageObjects}
                        >
                          <option value="">{loadingPageObjects ? 'Loading elements...' : 'Select Element'}</option>
                          {!loadingPageObjects && step.page && getObjectsForPage(step.page).map((obj, index) => (
                            <option key={`${step.page}-${obj.object_name}-${index}`} value={obj.object_name}>
                              {obj.object_name}
                            </option>
                          ))}
                          {!loadingPageObjects && !step.page && pageObjects.all_objects.map((obj, index) => (
                            <option key={`${obj.page_name}-${obj.object_name}-${index}`} value={obj.object_name}>
                              {obj.display_name}
                            </option>
                          ))}
                          {!loadingPageObjects && !readOnlyMode && <option value="__manual__">✏️ Type Custom Element Name</option>}
                        </select>
                        
                        {/* Always show manual input field for full freedom */}
                        {!readOnlyMode && (
                          <div className="relative">
                            <Input
                              value={step.element_name || ''}
                              onChange={(e) => updateStep(step.id, 'element_name', e.target.value)}
                              placeholder="Type any element name (full freedom to write custom names)"
                              className="w-full text-sm"
                              autoFocus={!step.element_name}
                            />
                            {!step.element_name && (
                              <div className="absolute right-2 top-1/2 transform -translate-y-1/2 text-gray-400 text-xs">
    
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    </td>

                    {/* Action Type */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="relative">
                        <select
                          value={isAssertionAction(normalizeActionType(step.action_type)) ? 'ASSERTION' : normalizeActionType(step.action_type)}
                          onChange={(e) => !readOnlyMode && handleActionTypeChange(step.id, e.target.value)}
                          onClick={() => {
                            if (!readOnlyMode) {
                              reopenPressKeyPicker(`step-${step.id}`, step.action_type);
                              reopenAssertionPicker(`step-${step.id}`, step.action_type);
                            }
                          }}
                          onFocus={() => {
                            if (!readOnlyMode) {
                              reopenPressKeyPicker(`step-${step.id}`, step.action_type);
                              reopenAssertionPicker(`step-${step.id}`, step.action_type);
                            }
                          }}
                          className={`w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-purple-500 text-sm ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                          disabled={readOnlyMode}
                        >
                          {ACTION_TYPES.map(action => (
                            <option key={action} value={action}>{getActionOptionLabel(action, step.values, step.action_type)}</option>
                          ))}
                        </select>
                        {normalizeActionType(step.action_type) === 'PRESS_KEY' && activePressKeyPicker === `step-${step.id}` && !readOnlyMode && (
                          <div className="absolute left-full bottom-0 z-20 ml-2 w-48 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
                            <div className="grid gap-1">
                              {PRESS_KEY_OPTIONS.map(keyOption => (
                                <button
                                  key={keyOption}
                                  type="button"
                                  onClick={() => handlePressKeySelection(step.id, keyOption)}
                                  className="rounded px-2 py-1 text-left text-xs text-gray-700 hover:bg-purple-50 hover:text-purple-700"
                                >
                                  {keyOption}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        {activeAssertionPicker === `step-${step.id}` && !readOnlyMode && (
                          <div className="absolute left-full bottom-0 z-20 ml-2 w-56 rounded-md border border-gray-200 bg-white p-2 shadow-lg">
                            <div className="grid gap-1">
                              {ASSERTION_OPTIONS.map(assertionOption => (
                                <button
                                  key={assertionOption}
                                  type="button"
                                  onClick={() => handleAssertionSelection(step.id, assertionOption)}
                                  className="rounded px-2 py-1 text-left text-xs text-gray-700 hover:bg-amber-50 hover:text-amber-700"
                                >
                                  {assertionOption}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        <select
                          value={step.secondary_action || ''}
                          onChange={(e) => {
                            if (!readOnlyMode) {
                              void applyRowSecondaryAction(step, e.target.value);
                            }
                          }}
                          className={`mt-2 w-full px-3 py-2 border border-rose-200 rounded-md focus:outline-none focus:ring-2 focus:ring-rose-400 text-sm ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                          disabled={readOnlyMode}
                        >
                          {SECONDARY_ACTION_OPTIONS.map((action) => (
                            <option key={action || 'none'} value={action}>
                              {getSecondaryActionDisplayLabel(action)}
                            </option>
                          ))}
                        </select>
                        {step.secondary_action === 'LOG_STEP' && (
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="mt-2 border-rose-200 text-rose-700 hover:bg-rose-50"
                            onClick={() => {
                              setSecondaryLogDraft(step.secondary_value || '');
                              setOpenSecondaryLogEditor(step.id);
                            }}
                            disabled={readOnlyMode}
                          >
                            {step.secondary_value ? 'Edit Log' : 'Add Log'}
                          </Button>
                        )}
                        {step.secondary_action && (
                          <div className="mt-1 text-xs font-medium text-rose-700">
                            {generatingValueTarget === step.id && step.secondary_action === 'AUTO_GENERATE_VALUE'
                              ? 'Generating AI value into the Values box...'
                              : step.secondary_action === 'LOG_STEP'
                              ? (step.secondary_value || 'No log message saved yet')
                              : step.secondary_action === 'AUTO_GENERATE_VALUE'
                                ? 'Uses the element name and step description to write a value into the Values box'
                                : 'Screenshot will be captured after the main action'}
                          </div>
                        )}
                      </div>
                    </td>

                    {/* Values */}
                    <td className="border border-gray-200 px-4 py-3">
                      <Input
                        value={step.values || ''}
                        onChange={(e) => !readOnlyMode && updateStep(step.id, 'values', e.target.value)}
                        placeholder="Input values"
                        className={`w-full ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                        disabled={readOnlyMode}
                      />
                    </td>

                    {/* XPath */}
                    <td className="border border-gray-200 px-4 py-3">
                      <div className="relative">
                        <Input
                          value={step.xpath || ''}
                          onChange={(e) => !readOnlyMode && updateStep(step.id, 'xpath', e.target.value)}
                          placeholder="Element XPath (auto-populated when element selected)"
                          className={`w-full font-mono text-xs ${readOnlyMode ? 'bg-gray-100 cursor-not-allowed' : ''}`}
                          disabled={readOnlyMode}
                        />
                        {step.xpath && pageObjects.all_objects.find(obj => 
                          obj.object_name === step.element_name && obj.xpath === step.xpath
                        ) && (
                          <div className="absolute right-2 top-2 text-green-500 text-xs">
                            ✓ Auto
                          </div>
                        )}
                      </div>
                    </td>

                    {/* Actions */}
                    <td className="border border-gray-200 px-4 py-3">
                      {readOnlyMode ? (
                        <div className="flex items-center justify-center">
                          <Badge variant="secondary" className="text-xs">Read Only</Badge>
                        </div>
                      ) : (
                        <div className="flex items-center justify-center space-x-1">
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => moveStepUp(index)}
                            disabled={index === 0}
                            className="h-8 w-8 p-0"
                          >
                            <ArrowUp className="w-3 h-3" />
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => moveStepDown(index)}
                            disabled={index === testSteps.length - 1}
                            className="h-8 w-8 p-0"
                          >
                            <ArrowDown className="w-3 h-3" />
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => insertStepAfter(index)}
                            className="border-green-200 text-green-600 h-8 w-8 p-0"
                          >
                            <PlusCircle className="w-3 h-3" />
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => deleteStep(step.id)}
                            className="border-red-200 text-red-600 h-8 w-8 p-0"
                          >
                            <Trash2 className="w-3 h-3" />
                          </Button>
                        </div>
                      )}
                    </td>
                  </Reorder.Item>
                ))}
              </Reorder.Group>
            </table>
          </div>

          {/* Suggest Next Step button */}
          {!readOnlyMode && testSteps.length > 0 && (
            <div className="flex justify-center mt-3">
              <Button
                variant="outline"
                size="sm"
                onClick={suggestNextStep}
                disabled={isSuggestingStep}
                className="gap-1.5 border-violet-300 text-violet-700 hover:bg-violet-50 dark:border-violet-700 dark:text-violet-300"
              >
                {isSuggestingStep
                  ? <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                  : <Sparkles className="h-3.5 w-3.5" />}
                {isSuggestingStep ? 'AI Thinking...' : 'Suggest Next Step'}
              </Button>
            </div>
          )}
          </>
        )}
      </CardContent>

      <Dialog open={openSecondaryLogEditor !== null} onOpenChange={(open) => {
        if (!open) {
          setOpenSecondaryLogEditor(null);
          setSecondaryLogDraft('');
        }
      }}>
        <DialogContent className="bg-white border-gray-200 max-w-lg">
          <DialogHeader>
            <DialogTitle className="text-gray-900">Log Step Message</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <Textarea
              value={secondaryLogDraft}
              onChange={(e) => setSecondaryLogDraft(e.target.value)}
              placeholder="Type the custom message to save after the main action completes"
              className="min-h-[140px] bg-gray-50 border-gray-200 text-gray-900"
            />
            <div className="flex justify-end space-x-2">
              <Button
                type="button"
                variant="outline"
                className="border-red-200 text-red-600 hover:bg-red-50"
                onClick={() => {
                  if (openSecondaryLogEditor === 'new') {
                    setNewStepData((prev) => ({
                      ...prev,
                      secondary_action: '',
                      secondary_value: '',
                    }));
                  } else if (typeof openSecondaryLogEditor === 'number') {
                    updateStepMultiple(openSecondaryLogEditor, {
                      secondary_action: '',
                      secondary_value: '',
                    });
                  }
                  setOpenSecondaryLogEditor(null);
                  setSecondaryLogDraft('');
                }}
              >
                Delete
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setOpenSecondaryLogEditor(null);
                  setSecondaryLogDraft('');
                }}
              >
                Cancel
              </Button>
              <Button
                type="button"
                className="bg-gradient-to-r from-rose-500 to-orange-500"
                onClick={() => {
                  if (openSecondaryLogEditor === 'new') {
                    setNewStepData((prev) => ({
                      ...prev,
                      secondary_action: 'LOG_STEP',
                      secondary_value: secondaryLogDraft,
                    }));
                  } else if (typeof openSecondaryLogEditor === 'number') {
                    updateStepMultiple(openSecondaryLogEditor, {
                      secondary_action: 'LOG_STEP',
                      secondary_value: secondaryLogDraft,
                    });
                  }
                  setOpenSecondaryLogEditor(null);
                  setSecondaryLogDraft('');
                }}
              >
                Save Log
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>

      <ReusableDesignComposer
        open={isReusableDesignOpen}
        onOpenChange={setIsReusableDesignOpen}
        selectedProject={selectedProject}
        selectedTestCase={testCaseId && testCaseName ? { id: testCaseId, name: testCaseName } : null}
        onCompositionSaved={handleReusableDesignSaved}
      />
    </Card>

    </>
  );
});

TestStepsGrid.displayName = 'TestStepsGrid';

export default TestStepsGrid;
