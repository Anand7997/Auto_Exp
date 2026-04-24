import React, { useEffect, useRef, useState } from 'react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Textarea } from '@/components/ui/textarea';
import { AnimatePresence, motion } from '@/components/ui/motion';
import {
  ChevronDown,
  Database,
  FileText,
  Loader2,
  PenTool,
  Plus,
  Search,
  Sparkles,
  TestTube,
  Upload,
  X,
} from 'lucide-react';
import type { BRDFile, Module, Project, TestCase } from '@/services/aiWorkflowService';

type GenerationMode = 'manual' | 'file';

interface ConfigurationPanelProps {
  projectName: string;
  setProjectName: (v: string) => void;
  selectedProject: Project | null;
  projects: Project[];
  projLoading: boolean;
  onSelectProject: (p: Project) => void;
  onOpenProjectList: () => void;
  onCreateProject: () => void;
  onClearProject: () => void;
  projCreating: boolean;
  moduleName: string;
  setModuleName: (v: string) => void;
  selectedModule: Module | null;
  modules: Module[];
  modLoading: boolean;
  onSelectModule: (m: Module) => void;
  onOpenModuleList: () => void;
  onCreateModule: () => void;
  onClearModule: () => void;
  modCreating: boolean;
  moduleDisabled: boolean;
  tcName: string;
  setTcName: (v: string) => void;
  selectedTC: TestCase | null;
  testCases: TestCase[];
  tcLoading: boolean;
  onSelectTC: (tc: TestCase) => void;
  onOpenTCList: () => void;
  onCreateTC: () => void;
  onClearTC: () => void;
  tcCreating: boolean;
  tcDisabled: boolean;
  genMode: GenerationMode;
  setGenMode: (v: GenerationMode) => void;
  nlPrompt: string;
  setNlPrompt: (v: string) => void;
  selectedBrdFiles: BRDFile[];
  onSelectFile: () => void;
  onClearSelectedFiles: () => void;
  onGenerate: () => void;
  generating: boolean;
  genDisabled: boolean;
  selectedAiModel: string;
  setSelectedAiModel: (v: string) => void;
  openaiModels: Array<{ value: string; label: string }>;
}

function PillButton({
  active,
  icon,
  label,
  onClick,
}: {
  active: boolean;
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex items-center gap-2 rounded-2xl border px-3 py-2 text-sm transition-all ${
        active
          ? 'border-blue-300 bg-blue-50 text-blue-700 shadow-sm'
          : 'border-slate-200 bg-white text-slate-500 hover:border-slate-300 hover:text-slate-700'
      }`}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

function SelectedState({
  label,
  helper,
  onClear,
}: {
  label: string;
  helper?: string;
  onClear: () => void;
}) {
  return (
    <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-3 py-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-emerald-800">{label}</p>
          {helper && <p className="mt-1 text-xs text-emerald-700">{helper}</p>}
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={onClear}
          className="h-7 w-7 rounded-full p-0 text-emerald-700 hover:bg-emerald-100 hover:text-emerald-900"
        >
          <X className="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>
  );
}

function InlineDropdown<T>({
  open,
  onClose,
  items,
  loading,
  searchQuery,
  setSearchQuery,
  onSelect,
  getLabel,
  getSubLabel,
  emptyMsg,
  icon,
  iconClassName,
}: {
  open: boolean;
  onClose: () => void;
  items: T[];
  loading: boolean;
  searchQuery: string;
  setSearchQuery: (v: string) => void;
  onSelect: (item: T) => void;
  getLabel: (item: T) => string;
  getSubLabel?: (item: T) => string;
  emptyMsg: string;
  icon: React.FC<{ className?: string }>;
  iconClassName: string;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) {
        onClose();
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, [open, onClose]);

  if (!open) return null;

  const filtered = items.filter((item) =>
    getLabel(item).toLowerCase().includes(searchQuery.toLowerCase()),
  );

  const Icon = icon;

  return (
    <motion.div
      ref={ref}
      initial={{ height: 0, opacity: 0 }}
      animate={{ height: 'auto', opacity: 1 }}
      exit={{ height: 0, opacity: 0 }}
      transition={{ duration: 0.16 }}
      className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_16px_40px_rgba(15,23,42,0.08)]"
    >
      <div className="border-b border-slate-100 p-2">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <Input
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="Search..."
            className="h-9 rounded-xl border-slate-200 bg-slate-50 pl-9 text-sm"
            autoFocus
          />
        </div>
      </div>

      <div className="max-h-56 overflow-y-auto py-1">
        {loading ? (
          <div className="flex items-center justify-center gap-2 px-4 py-8 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading options...
          </div>
        ) : filtered.length === 0 ? (
          <div className="px-4 py-8 text-center text-sm text-slate-500">{emptyMsg}</div>
        ) : (
          filtered.map((item, index) => {
            const label = getLabel(item);
            const helper = getSubLabel?.(item);

            return (
              <button
                key={index}
                type="button"
                onClick={() => {
                  onSelect(item);
                  onClose();
                }}
                className="flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-slate-50"
              >
                <div className={`flex h-9 w-9 items-center justify-center rounded-xl ${iconClassName}`}>
                  <Icon className="h-4 w-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-800">{label}</p>
                  {helper && <p className="truncate text-xs text-slate-500">{helper}</p>}
                </div>
              </button>
            );
          })
        )}
      </div>
    </motion.div>
  );
}

function PickerSection<T>({
  title,
  icon,
  accentClassName,
  placeholder,
  value,
  setValue,
  selectedLabel,
  selectedHelper,
  onClear,
  onCreate,
  creating,
  createLabel,
  onOpenList,
  dropdownOpen,
  setDropdownOpen,
  listItems,
  listLoading,
  searchValue,
  setSearchValue,
  onSelectListItem,
  getListLabel,
  getListSubLabel,
  emptyMsg,
  disabled = false,
}: {
  title: string;
  icon: React.ReactNode;
  accentClassName: string;
  placeholder: string;
  value: string;
  setValue: (v: string) => void;
  selectedLabel?: string | null;
  selectedHelper?: string;
  onClear: () => void;
  onCreate: () => void;
  creating: boolean;
  createLabel: string;
  onOpenList: () => void;
  dropdownOpen: boolean;
  setDropdownOpen: (v: boolean) => void;
  listItems: T[];
  listLoading: boolean;
  searchValue: string;
  setSearchValue: (v: string) => void;
  onSelectListItem: (item: T) => void;
  getListLabel: (item: T) => string;
  getListSubLabel?: (item: T) => string;
  emptyMsg: string;
  disabled?: boolean;
}) {
  return (
    <section className={disabled ? 'opacity-50' : ''}>
      <div className="mb-3 flex items-center gap-2">
        <div className={`flex h-9 w-9 items-center justify-center rounded-2xl ${accentClassName}`}>
          {icon}
        </div>
        <div>
          <p className="text-sm font-semibold text-slate-900">{title}</p>
          <p className="text-xs text-slate-500">
            {selectedLabel ? 'Selected and ready for the workflow' : `Create or choose a ${title.toLowerCase()}`}
          </p>
        </div>
      </div>

      {selectedLabel ? (
        <SelectedState label={selectedLabel} helper={selectedHelper} onClear={onClear} />
      ) : (
        <div className="space-y-3">
          <div className="flex gap-2">
            <Input
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder={placeholder}
              className="h-11 rounded-2xl border-slate-200 bg-white"
              disabled={disabled}
            />
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                onOpenList();
                setDropdownOpen(!dropdownOpen);
                setSearchValue('');
              }}
              className="h-11 rounded-2xl border-slate-200 px-4 text-slate-700"
              disabled={disabled}
            >
              <ChevronDown className={`mr-1.5 h-4 w-4 transition-transform ${dropdownOpen ? 'rotate-180' : ''}`} />
              Select
            </Button>
          </div>

          <AnimatePresence>
            <InlineDropdown<T>
              open={dropdownOpen && !disabled}
              onClose={() => setDropdownOpen(false)}
              items={listItems}
              loading={listLoading}
              searchQuery={searchValue}
              setSearchQuery={setSearchValue}
              onSelect={(item) => {
                onSelectListItem(item);
                setDropdownOpen(false);
              }}
              getLabel={getListLabel}
              getSubLabel={getListSubLabel}
              emptyMsg={emptyMsg}
              icon={
                title === 'Project'
                  ? Database
                  : title === 'Module'
                    ? TestTube
                    : FileText
              }
              iconClassName={accentClassName}
            />
          </AnimatePresence>

          <Button
            type="button"
            onClick={onCreate}
            disabled={disabled || !value.trim() || creating}
            className="h-11 w-full rounded-2xl bg-slate-900 text-white shadow-sm hover:bg-slate-800"
          >
            {creating ? (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            ) : (
              <Plus className="mr-2 h-4 w-4" />
            )}
            {createLabel}
          </Button>
        </div>
      )}
    </section>
  );
}

export function ConfigurationPanel({
  projectName,
  setProjectName,
  selectedProject,
  projects,
  projLoading,
  onSelectProject,
  onOpenProjectList,
  onCreateProject,
  onClearProject,
  projCreating,
  moduleName,
  setModuleName,
  selectedModule,
  modules,
  modLoading,
  onSelectModule,
  onOpenModuleList,
  onCreateModule,
  onClearModule,
  modCreating,
  moduleDisabled,
  tcName,
  setTcName,
  selectedTC,
  testCases,
  tcLoading,
  onSelectTC,
  onOpenTCList,
  onCreateTC,
  onClearTC,
  tcCreating,
  tcDisabled,
  genMode,
  setGenMode,
  nlPrompt,
  setNlPrompt,
  selectedBrdFiles,
  onSelectFile,
  onClearSelectedFiles,
  onGenerate,
  generating,
  genDisabled,
  selectedAiModel,
  setSelectedAiModel,
  openaiModels,
}: ConfigurationPanelProps) {
  const [projDropOpen, setProjDropOpen] = useState(false);
  const [modDropOpen, setModDropOpen] = useState(false);
  const [tcDropOpen, setTcDropOpen] = useState(false);
  const [projSearch, setProjSearch] = useState('');
  const [modSearch, setModSearch] = useState('');
  const [tcSearch, setTcSearch] = useState('');

  const tcIdentifier = selectedTC?.testcase_id || selectedTC?.tc_id;
  const primarySelectedDocument = selectedBrdFiles[0] ?? null;
  const batchMode = genMode === 'file' && !selectedTC;

  return (
    <div className="flex h-full flex-col bg-[#fcfbf8]">
      <div className="border-b border-slate-200 px-5 py-5">
        <div className="flex items-start gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-900 text-white shadow-sm">
            <Sparkles className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Workflow Setup</h2>
            <p className="mt-1 text-sm text-slate-500">
              Configure the entities and AI input that drive the graph on the left.
            </p>
          </div>
        </div>
      </div>

      <ScrollArea className="flex-1">
        <div className="space-y-6 p-5">
          <div className="rounded-[28px] border border-slate-200 bg-white p-4 shadow-[0_12px_36px_rgba(15,23,42,0.04)]">
            <div className="mb-3 flex items-center justify-between">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-400">Builder state</p>
              <Badge className="rounded-full bg-blue-50 px-2.5 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-50">
                {selectedProject ? 'In progress' : 'Draft'}
              </Badge>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div className="rounded-2xl bg-slate-50 px-3 py-2">
                <p className="text-[11px] uppercase tracking-wide text-slate-400">Project</p>
                <p className="mt-1 truncate text-sm font-semibold text-slate-800">
                  {selectedProject?.name || selectedProject?.project_name || 'Not set'}
                </p>
              </div>
              <div className="rounded-2xl bg-slate-50 px-3 py-2">
                <p className="text-[11px] uppercase tracking-wide text-slate-400">Module</p>
                <p className="mt-1 truncate text-sm font-semibold text-slate-800">
                  {selectedModule?.module_name || 'Not set'}
                </p>
              </div>
              <div className="rounded-2xl bg-slate-50 px-3 py-2">
                <p className="text-[11px] uppercase tracking-wide text-slate-400">Mode</p>
                <p className="mt-1 truncate text-sm font-semibold text-slate-800">
                  {genMode === 'manual' ? 'Manual prompt' : 'Requirement docs'}
                </p>
              </div>
            </div>
          </div>

          <PickerSection<Project>
            title="Project"
            icon={<Database className="h-4 w-4 text-violet-700" />}
            accentClassName="bg-violet-50 text-violet-700"
            placeholder="Enter project name"
            value={projectName}
            setValue={setProjectName}
            selectedLabel={selectedProject?.name || selectedProject?.project_name || null}
            selectedHelper={selectedProject?.description}
            onClear={onClearProject}
            onCreate={onCreateProject}
            creating={projCreating}
            createLabel="Create project"
            onOpenList={onOpenProjectList}
            dropdownOpen={projDropOpen}
            setDropdownOpen={setProjDropOpen}
            listItems={projects}
            listLoading={projLoading}
            searchValue={projSearch}
            setSearchValue={setProjSearch}
            onSelectListItem={onSelectProject}
            getListLabel={(project) => project.name || project.project_name || ''}
            getListSubLabel={(project) => project.description || 'Existing workspace'}
            emptyMsg="No projects found."
          />

          <PickerSection<Module>
            title="Module"
            icon={<TestTube className="h-4 w-4 text-sky-700" />}
            accentClassName="bg-sky-50 text-sky-700"
            placeholder="Enter module name"
            value={moduleName}
            setValue={setModuleName}
            selectedLabel={selectedModule?.module_name || null}
            selectedHelper={selectedModule?.description}
            onClear={onClearModule}
            onCreate={onCreateModule}
            creating={modCreating}
            createLabel="Create module"
            onOpenList={onOpenModuleList}
            dropdownOpen={modDropOpen}
            setDropdownOpen={setModDropOpen}
            listItems={modules}
            listLoading={modLoading}
            searchValue={modSearch}
            setSearchValue={setModSearch}
            onSelectListItem={onSelectModule}
            getListLabel={(module) => module.module_name || ''}
            getListSubLabel={(module) => module.description || 'Module in selected project'}
            emptyMsg="No modules found."
            disabled={moduleDisabled}
          />

          <PickerSection<TestCase>
            title="Test Case"
            icon={<FileText className="h-4 w-4 text-amber-700" />}
            accentClassName="bg-amber-50 text-amber-700"
            placeholder="Enter test case name"
            value={tcName}
            setValue={setTcName}
            selectedLabel={selectedTC?.name || selectedTC?.test_case_name || null}
            selectedHelper={tcIdentifier ? `ID: ${tcIdentifier}` : 'Target case for generated steps'}
            onClear={onClearTC}
            onCreate={onCreateTC}
            creating={tcCreating}
            createLabel="Create test case"
            onOpenList={onOpenTCList}
            dropdownOpen={tcDropOpen}
            setDropdownOpen={setTcDropOpen}
            listItems={testCases}
            listLoading={tcLoading}
            searchValue={tcSearch}
            setSearchValue={setTcSearch}
            onSelectListItem={onSelectTC}
            getListLabel={(testCase) => testCase.name || testCase.test_case_name || ''}
            getListSubLabel={(testCase) => testCase.testcase_id || testCase.tc_id || testCase.priority || 'Existing test case'}
            emptyMsg="No test cases found."
            disabled={tcDisabled}
          />

          <section className={genDisabled ? 'opacity-50' : ''}>
            <div className="mb-3 flex items-center gap-2">
              <div className="flex h-9 w-9 items-center justify-center rounded-2xl bg-fuchsia-50 text-fuchsia-700">
                <Sparkles className="h-4 w-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900">AI Input</p>
                <p className="text-xs text-slate-500">
                  Choose how the workflow should feed context into the AI engine.
                </p>
              </div>
            </div>

            <div className="space-y-4 rounded-[28px] border border-slate-200 bg-white p-4 shadow-[0_12px_36px_rgba(15,23,42,0.04)]">
              <div className="flex flex-wrap gap-2">
                <PillButton
                  active={genMode === 'manual'}
                  icon={<PenTool className="h-4 w-4" />}
                  label="Manual prompt"
                  onClick={() => setGenMode('manual')}
                />
                <PillButton
                  active={genMode === 'file'}
                  icon={<Upload className="h-4 w-4" />}
                  label="Requirement docs"
                  onClick={() => setGenMode('file')}
                />
              </div>

              {genMode === 'manual' ? (
                <div className="space-y-2">
                  <label className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">
                    Prompt
                  </label>
                  <Textarea
                    value={nlPrompt}
                    onChange={(event) => setNlPrompt(event.target.value)}
                    placeholder="Describe the target journey, validations, data points, and assertions the AI should turn into steps."
                    className="min-h-[132px] rounded-2xl border-slate-200 bg-slate-50 text-sm"
                    disabled={genDisabled}
                  />
                  <p className="text-xs text-slate-500">
                    Manual mode generates steps for a selected test case using your natural-language description.
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between rounded-2xl border border-slate-200 bg-slate-50 px-3 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-slate-800">
                        {selectedBrdFiles.length === 0
                          ? 'No requirement documents selected'
                          : selectedBrdFiles.length === 1
                            ? primarySelectedDocument?.filename
                            : `${selectedBrdFiles.length} requirement documents selected`}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        {batchMode
                          ? 'Batch mode will create test cases and steps inside the chosen module.'
                          : 'Document mode will enrich the currently selected test case.'}
                      </p>
                    </div>
                    {selectedBrdFiles.length > 0 && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={onClearSelectedFiles}
                        className="h-8 w-8 rounded-full p-0 text-slate-500 hover:bg-slate-200 hover:text-slate-700"
                      >
                        <X className="h-4 w-4" />
                      </Button>
                    )}
                  </div>

                  <div className="flex gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={onSelectFile}
                      className="h-11 flex-1 rounded-2xl border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                      disabled={genDisabled}
                    >
                      <Upload className="mr-2 h-4 w-4" />
                      Browse documents
                    </Button>
                    <Badge className="rounded-2xl bg-slate-100 px-3 py-2 text-slate-600 hover:bg-slate-100">
                      {selectedBrdFiles.length} selected
                    </Badge>
                  </div>
                </div>
              )}

              <div className="space-y-2">
                <label className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-400">
                  Model
                </label>
                <select
                  value={selectedAiModel}
                  onChange={(event) => setSelectedAiModel(event.target.value)}
                  className="h-11 w-full rounded-2xl border border-slate-200 bg-slate-50 px-3 text-sm text-slate-800 outline-none transition-colors focus:border-blue-300"
                >
                  {openaiModels.map((model) => (
                    <option key={model.value} value={model.value}>
                      {model.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="rounded-2xl border border-blue-100 bg-blue-50 px-3 py-3">
                <p className="text-sm font-semibold text-blue-900">Run summary</p>
                <p className="mt-1 text-xs text-blue-800">
                  {genMode === 'manual'
                    ? 'Manual mode requires a selected test case and a natural-language prompt.'
                    : batchMode
                      ? 'File mode will generate test cases and steps directly from the selected requirement docs.'
                      : 'File mode will generate steps for the selected test case from one requirement doc.'}
                </p>
              </div>

              <Button
                type="button"
                onClick={onGenerate}
                disabled={
                  genDisabled ||
                  generating ||
                  (genMode === 'manual' ? !nlPrompt.trim() || !selectedTC : selectedBrdFiles.length === 0)
                }
                className="h-12 w-full rounded-2xl bg-blue-600 text-white shadow-[0_18px_40px_rgba(37,99,235,0.28)] hover:bg-blue-500"
              >
                {generating ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Running workflow...
                  </>
                ) : (
                  <>
                    <Sparkles className="mr-2 h-4 w-4" />
                    {batchMode ? 'Generate test cases and steps' : 'Generate AI steps'}
                  </>
                )}
              </Button>
            </div>
          </section>
        </div>
      </ScrollArea>
    </div>
  );
}
