import type { Dispatch, RefObject, SetStateAction } from "react";
import { useEffect, useState } from "react";

import AppShell from "../AppShell";
import { SlideOver } from "../components/SlideOver";
import { LearningStrip } from "../features/learning/LearningStrip";
import { MemoryPanel } from "../features/learning-memory/MemoryPanel";
import { SourcesPanel } from "../features/rag/SourcesPanel";
import { UploadLearningPrompt } from "../features/rag/UploadLearningPrompt";
import { RAG_UPLOAD_ACCEPT, RAG_UPLOAD_HELP_TEXT } from "../features/rag/uploadContract";
import { SettingsPanel } from "../features/settings/SettingsPanel";
import { SkillPanel } from "../features/skills/SkillPanel";
import { useAuthRequired } from "./useAuthRequired";
import { ThemeContext, useWorkspaceTheme } from "../features/settings/ThemePicker";
import { useTypographyPreference } from "../features/settings/typographyPreference";
import { ExternalDataFirstUseNotice } from "../features/settings/ExternalDataFirstUseNotice";
import { WorkspaceActions } from "../features/single-chat/WorkspaceActions";
import { useFireflyLessonController } from "../features/learning/FireflyLessonContext";
import { closureActionLabel, taskContractFromRoute } from "../features/task/taskContract";
import type { BranchLink, MessageReply } from "../features/single-chat/messageReply";
import { ChatPanel } from "../features/single-chat/ChatPanel";
import { MemoryConsentBadge } from "../features/chat/MemoryConsentBadge";
import { SessionNavigator } from "../features/sessions/SessionNavigator";
import { WorkspaceTransitionDialog } from "../features/sessions/WorkspaceTransitionDialog";
import { useWorkspaceTransitionGuard } from "../features/sessions/workspaceTransitionGuard";
import { GlobalNotices } from "../layout/GlobalNotices";
import type { ApiSnapshot, ChatSettings, DrawerId, RagSettings } from "../types";
import { ExtensionDrawers } from "./ExtensionDrawers";
import type { ExtensionViewModel } from "./useExtensionRuntime";
import type { LearningSessionRuntime } from "./useLearningSessionRuntime";
import { useWorkspace } from "./WorkspaceProvider";
import { ReadingLayout, ReadingWorkspaceProvider } from "../features/reading/ReadingWorkspace";
import { PanelResizeHandle } from "../features/reading/PanelResizeHandle";
import type { useWorkspaceControllers } from "./useWorkspaceControllers";

type Controllers = ReturnType<typeof useWorkspaceControllers>;
type LearningView = LearningSessionRuntime["view"];

export function WorkspaceView({
  snapshot,
  refresh,
  fileInputRef,
  ui,
  controllers,
  learningView,
  extensionView,
}: {
  snapshot: ApiSnapshot;
  refresh: () => Promise<void>;
  fileInputRef: RefObject<HTMLInputElement | null>;
  ui: {
    input: string;
    setInput: Dispatch<SetStateAction<string>>;
    ragEnabled: boolean;
    setRagEnabled: Dispatch<SetStateAction<boolean>>;
    chatSettings: ChatSettings;
    setChatSettings: Dispatch<SetStateAction<ChatSettings>>;
    ragSettings: RagSettings;
    setRagSettings: Dispatch<SetStateAction<RagSettings>>;
    keepCurrentRole: boolean;
    setKeepCurrentRole: Dispatch<SetStateAction<boolean>>;
    conversationInstruction: string;
    setConversationInstruction: Dispatch<SetStateAction<string>>;
    operationError: string;
    setOperationError: Dispatch<SetStateAction<string>>;
  };
  controllers: Controllers;
  learningView: LearningView;
  extensionView: ExtensionViewModel;
}) {
  const {
    roleController,
    settingsController,
    webLookupController,
    memoryController,
    ragController,
    uploadController,
    chatController,
  } = controllers;
  const { state, dispatch } = useWorkspace();
  const typography = useTypographyPreference();
  const appearance = useWorkspaceTheme();
  const [readingNavigationKey, setReadingNavigationKey] = useState(0);
  const [sourcesInitialTab, setSourcesInitialTab] = useState<"answer" | "library">("answer");
  // Slice C/D: only the explicitly selected attachments travel with this message.
  const [attachmentSelection, setAttachmentSelection] = useState<string[]>([]);

  useEffect(() => {
    // Switching sessions must never carry a previous selection into the new one.
    setAttachmentSelection([]);
  }, [learningView.sessionId]);
  const openDrawer = (drawer: DrawerId) => {
    if (drawer === "sources") setSourcesInitialTab("answer");
    dispatch({ type: "OPEN_DRAWER", drawer });
  };
  const openReadingLibrary = () => {
    setSourcesInitialTab("library");
    dispatch({ type: "OPEN_DRAWER", drawer: "sources" });
  };
  const closeDrawer = () => dispatch({ type: "CLOSE_DRAWER" });
  // G16 decision 1: badge only participates under the ask policy.
  const memoryPolicy = String(
    snapshot.runtimeSettings?.settings?.memory_policy ?? "auto",
  );

  const cloudContext = snapshot.runtimeSettings?.settings?.cloud_context_policy;
  const allowOpenerContext = !!snapshot.runtimeSettings?.settings &&
    ["recent_chat", "allow_local_evidence"].includes(cloudContext ?? "allow_local_evidence") &&
    ["auto", "普通"].includes(ui.chatSettings.selectedMode);
  const observed = !learningView.isSending && webLookupController.observing ? webLookupController.result : null;
  const restoredOperation = observed?.active_operation_id
    ? { runId: observed.run_id, operationId: observed.active_operation_id } : undefined;
  const waitingAnswer = chatController.waitingAnswer;
  const runOwner = (webLookupController.result?.research_context.owner as { turn_id?: string } | undefined)?.turn_id;
  const answerPending = !!waitingAnswer && !restoredOperation && !webLookupController.canResume;
  const stopRestored = () => {
    if (waitingAnswer) chatController.stopWaitingAnswer();
    if (restoredOperation) webLookupController.cancel();
  };
  const textOnly = !!chatController.researchProgress?.supplement_operation_id ||
    observed?.research_context.autonomous_supplements === true;
  const acceptsInput = !!restoredOperation && !webLookupController.isBusy && !observed?.cancel_requested_at;
  const submit = async (event: React.FormEvent, question?: string, openerIndex?: number) => {
    event.preventDefault();
    const attachmentIds = attachmentSelection;
    const accepted = await chatController.send(question ?? ui.input.trim(), undefined, {
      restoredOperation,
      attachmentIds, openerIndex: allowOpenerContext ? openerIndex : undefined,
    });
    // Failed supplements retain their selection for retry; preserve files
    // selected while this request was in flight as well.
    if (accepted !== false) {
      setAttachmentSelection(current => current.filter(id => !attachmentIds.includes(id)));
    }
    return accepted;
  };

  const requestUpload = (mode: "upload" | "rebuild" = "upload") => {
    uploadController.setMode(mode);
    fileInputRef.current?.click();
  };

  const handleUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? []);
    if (!files.length) return;
    const selectedMode = uploadController.mode;
    if (
      selectedMode === "rebuild" &&
      !window.confirm(
        `将用本次 ${files.length} 个文件重建整个资料索引，现有资料索引会被替换。继续吗？`,
      )
    ) {
      event.target.value = "";
      uploadController.setMode("upload");
      return;
    }
    await uploadController.upload(files);
    uploadController.setMode("upload");
    event.target.value = "";
  };

  const partialErrors = Object.entries(snapshot.errors ?? {}).filter(
    ([key]) => key !== "health",
  );
  const tokenRequired = useAuthRequired();
  const transitionGuard = useWorkspaceTransitionGuard({
    isSending: learningView.isSending,
    hasUserMessages: chatController.messages.some((message) => message.role === "user"),
    summaryStatus: learningView.sessionSummary?.status,
    memoryBusy:
      memoryController.isPreviewing ||
      memoryController.isCommitting ||
      Boolean(
        memoryController.closureRun &&
          ["created", "collecting", "generating", "committing"].includes(
            memoryController.closureRun.status,
          ),
    ),
    memoryPreviewReady: Boolean(
      (memoryController.run?.status === "previewed" && memoryController.preview?.writable) ||
        memoryController.closureRun?.status === "preview_ready",
    ),
    researchStatus: webLookupController.result?.status,
    researchBusy: webLookupController.isBusy,
    ragWriteBusy: uploadController.isUploading,
  });
  const closeTransitionSource = () => {
    if (state.activeDrawer) closeDrawer();
  };
  // Only the navigation shortcuts live in this page. Each answer belongs
  // to its own ordinary saved session. No transcript copy in browser storage.
  const [branches, setBranches] = useState<BranchLink[]>([]);
  const [draftBranch, setDraftBranch] = useState<{link: BranchLink; excerpt?: MessageReply} | null>(null);
  useEffect(() => {
    if (!draftBranch) return;
    if (draftBranch.link.child !== learningView.sessionId) {
      setDraftBranch(null);
    } else if (chatController.messages.some(message => message.role === "user")) {
      setBranches(current => [...current, draftBranch.link]);
      setDraftBranch(null);
    }
  }, [draftBranch, learningView.sessionId, chatController.messages]);
  const branchQuestion = (turn: string, question: string, excerpt?: MessageReply) => {
    const parent = learningView.sessionId;
    if (!parent || ui.input.trim() || learningView.isSending) return;
    closeTransitionSource();
    transitionGuard.request("new", () => {
      setReadingNavigationKey(key => key + 1);
      return chatController.startNewSession({
        question,
        created: child => setDraftBranch({link: {parent, turn, child}, excerpt}),
      });
    });
  };
  const requestNewSession = () => {
    closeTransitionSource();
    transitionGuard.request("new", () => {
      setReadingNavigationKey(key => key + 1);
      return chatController.startNewSession();
    });
  };
  const requestRestoreSession = (sessionId: string) => {
    closeTransitionSource();
    transitionGuard.request("switch", () => {
      setReadingNavigationKey(key => key + 1);
      return chatController.restoreSession(sessionId);
    });
  };
  const requestArchiveSession = (sessionId: string) => {
    closeTransitionSource();
    transitionGuard.request("archive", () => {
      setReadingNavigationKey(key => key + 1);
      return chatController.archiveCurrentSession(sessionId);
    });
  };

  const lesson = useFireflyLessonController();
  const task = taskContractFromRoute(chatController.lastChat?.route);
  const showLearning = learningView.learningResume?.status === "active" || task?.learning_state_enabled
    || (!task && (lesson?.state.active || learningView.learningResumeError || learningView.learningResume?.status === "legacy"));
  const workspaceActions=<WorkspaceActions
    onRefresh={refresh}
    usage={snapshot.runtimeSettings?.runtime_profile?.process_usage}
    budget={snapshot.runtimeSettings?.runtime_profile?.budget}
    serviceOnline={snapshot.health?.status === "ok" && !snapshot.errors?.health}
    onUploadClick={()=>{closeDrawer();requestUpload("upload");}} onOpenDrawer={openDrawer}
    onEndSession={async()=>{if(!learningView.sessionId)return;await memoryController.generateFromSession(learningView.sessionId);openDrawer("memory");}}
    isEndingSession={memoryController.isPreviewing} isSending={learningView.isSending}
    canClose={chatController.messages.some(message=>message.role === "user")}
    closureLabel={closureActionLabel(taskContractFromRoute(chatController.lastChat?.route))}
  />;

  return (
    <ReadingWorkspaceProvider
      webPolicy={String(snapshot.runtimeSettings?.settings?.web_policy ?? "off")}
      sessionId={learningView.sessionId}
      navigationKey={readingNavigationKey}
      hasDraft={Boolean(ui.input.trim())}
      documents={uploadController.documents?.documents ?? []}
      refreshDocuments={uploadController.refreshDocuments}
      isSending={learningView.isSending}
      onAsk={(prompt) => ui.setInput(current => current.trim() ? `${current}\n\n${prompt}` : prompt)}
      onOpen={closeDrawer}
      onBrowse={openReadingLibrary}
    >
    <ThemeContext.Provider value={appearance}>
    <AppShell typography={typography} theme={appearance.theme}>
      <input
        accept={RAG_UPLOAD_ACCEPT}
        aria-describedby="rag-upload-policy"
        aria-label="上传资料"
        className="visually-hidden"
        multiple
        onChange={handleUpload}
        ref={fileInputRef}
        type="file"
      />
      <span className="visually-hidden" id="rag-upload-policy">
        {RAG_UPLOAD_HELP_TEXT}
      </span>
      <SessionNavigator
        sessions={snapshot.sessions}
        activeSessionId={learningView.sessionId}
        isSending={learningView.isSending}
        onRestore={requestRestoreSession}
        onArchive={requestArchiveSession}
        onNewSession={requestNewSession}
        onSessionChanged={refresh}
        actions={workspaceActions}
      />
      <PanelResizeHandle panel="sidebar" />
      <ReadingLayout>
      <div className="chat-column">
        <UploadLearningPrompt
          phase={uploadController.flowPhase}
          status={uploadController.status}
          detail={uploadController.detail}
          uploadCount={uploadController.lastUploadCount}
          onStartLearning={() => {
            ui.setInput("请基于刚上传的资料开始系统学习。先和我确认学习目标，再逐步讲解并验证我的理解：");
            uploadController.dismissFlow();
          }}
          onAskDirectly={() => {
            ui.setInput("请基于刚上传的资料回答我的问题：");
            uploadController.dismissFlow();
          }}
          onChooseAgain={() => {
            uploadController.dismissFlow();
            requestUpload("upload");
          }}
          onDismiss={uploadController.dismissFlow}
        />
        <MemoryConsentBadge
          key={learningView.sessionId}
          revision={chatController.messages.length + Number(learningView.isSending)}
          memoryPolicy={memoryPolicy}
          onChanged={() => void refresh()}
          sessionId={learningView.sessionId}
        />
        <ChatPanel
          learningState={showLearning && chatController.messages.some(message => message.role === "user") ? (
            <LearningStrip
              resume={learningView.learningResume}
              resumeError={learningView.learningResumeError}
              sessionId={learningView.sessionId ?? undefined}
              onRevalidated={learningView.refreshLearningResume}
              lastChat={chatController.lastChat}
              visitedPhases={learningView.visitedPhases}
              memoryStatus={snapshot.memoryStatus}
            />
          ) : null}
          sessionId={learningView.sessionId}
          sessionNavigation={learningView.activeSession}
          messages={chatController.messages}
          usedOpener={chatController.usedOpener}
          branches={draftBranch ? [...branches, draftBranch.link] : branches}
          branchExcerpt={draftBranch?.link.child === learningView.sessionId ? draftBranch?.excerpt : undefined}
          onBranch={branchQuestion}
          onVisitBranch={requestRestoreSession}
          input={ui.input}
          setInput={ui.setInput}
          selectedRole={ui.chatSettings.selectedRole}
          onSelectRole={role=>ui.setChatSettings(current=>({...current,selectedRole:role}))}
          isSending={learningView.isSending || !!restoredOperation || answerPending}
          allowOpenerContext={allowOpenerContext}
          onSubmit={submit}
          onStop={restoredOperation || answerPending ? stopRestored : chatController.stop}
          streamRecovery={learningView.streamRecovery}
          onContinueInterruptedReply={() => chatController.continueInterrupted(allowOpenerContext)}
          onRetry={() => chatController.retry(allowOpenerContext)}
          onAbandonInterruptedReply={learningView.abandonRecovery}
          onCopyInterruptedReply={chatController.copyInterrupted}
          onUploadClick={() => requestUpload("upload")}
          onSaveDiscussion={async file => {
            await uploadController.saveDiscussion(file);
            openReadingLibrary();
          }}
          onQuickPrompt={ui.setInput}
          onStartNewTopic={requestNewSession}
          lastChat={chatController.lastChat}
          ragEnabled={ui.ragEnabled}
          memoryStatus={snapshot.memoryStatus}
          onOpenDrawer={openDrawer}
          sourcesOpen={state.activeDrawer === "sources"}
          onToggleSources={() => state.activeDrawer === "sources" ? closeDrawer() : openDrawer("sources")}
          onEndSession={async () => {
            if (!learningView.sessionId) return;
            await memoryController.generateFromSession(learningView.sessionId);
            openDrawer("memory");
          }}
          isEndingSession={memoryController.isPreviewing}
          researchRun={webLookupController.result}
          waitingResearchAnswer={answerPending}
          restoredResearchAnswer={!!runOwner && chatController.restoredAnswerId === runOwner}
          onRecoverAnswer={runOwner && chatController.interruptedTurnId === runOwner &&
            webLookupController.result?.owner_thread_id === chatController.threadId
            ? chatController.recoverAnswer : undefined}
          researchReconnecting={webLookupController.reconnecting}
          researchProgress={chatController.researchProgress}
          researchReplies={chatController.researchReplies}
          onReplyVisible={chatController.onReplyVisible}
          onAnswerVisible={chatController.onAnswerVisible}
          answerTurnId={chatController.answerTurnId}
          canSteer={(chatController.canSteer || (acceptsInput && textOnly)) && !(textOnly && attachmentSelection.length)}
          canQueue={chatController.canQueue || acceptsInput}
          onQueue={async question => {
            const attachmentIds = attachmentSelection;
            if (await chatController.queue(question, attachmentIds, restoredOperation)) {
              setAttachmentSelection(current => current.filter(id => !attachmentIds.includes(id)));
            }
          }}
          onSendQueued={chatController.sendQueued}
          isSteering={chatController.isSteering}
          onEnsureSession={chatController.ensureSession}
          attachmentSelection={attachmentSelection}
          onAttachmentSelectionChange={setAttachmentSelection}
          isResearchBusy={webLookupController.isBusy}
          canRetryResearch={webLookupController.canRetry}
          canResumeResearch={webLookupController.canResume}
          useResearchInChat={webLookupController.useInChat}
          onSelectResearch={webLookupController.canUse ? webLookupController.setUseInChat : undefined}
          enterToSend={snapshot.runtimeSettings?.settings?.enter_to_send !== false}
          showModelReasoning={snapshot.runtimeSettings?.settings?.show_model_reasoning === true}
          onRetryResearch={() => void webLookupController.retry()}
          onResumeResearch={() => void webLookupController.resume()}
          firstUseNotice={snapshot.runtimeSettings?.settings ? (
            <ExternalDataFirstUseNotice
              webPolicy={String(snapshot.runtimeSettings.settings.web_policy ?? "auto")}
              cloudContextPolicy={String(
                snapshot.runtimeSettings.settings.cloud_context_policy ?? "allow_local_evidence",
              )}
              onOpenSettings={() => openDrawer("settings")}
            />
          ) : null}
        />
      </div>

      </ReadingLayout>
      <SlideOver open={state.activeDrawer === "sessions"} title="会话历史" onClose={closeDrawer}>
        <SessionNavigator
          sessions={snapshot.sessions}
          activeSessionId={learningView.sessionId}
          isSending={learningView.isSending}
          onRestore={requestRestoreSession}
          onArchive={requestArchiveSession}
          onNewSession={requestNewSession}
          onSessionChanged={refresh}
          actions={workspaceActions}
          variant="panel"
        />
      </SlideOver>

      <SlideOver open={state.activeDrawer === "settings"} title="设置" onClose={closeDrawer}>
        <SettingsPanel
          snapshot={snapshot}
          ragEnabled={ui.ragEnabled}
          setRagEnabled={ui.setRagEnabled}
          chatSettings={ui.chatSettings}
          setChatSettings={ui.setChatSettings}
          ragSettings={ui.ragSettings}
          setRagSettings={ui.setRagSettings}
          onSaveSettings={settingsController.save}
          isSavingSettings={settingsController.isSaving}
          onLoadRole={roleController.load}
          roleDetail={roleController.detail}
          keepCurrentRole={ui.keepCurrentRole}
          setKeepCurrentRole={ui.setKeepCurrentRole}
          conversationInstruction={ui.conversationInstruction}
          setConversationInstruction={ui.setConversationInstruction}
          isSending={learningView.isSending}
          refresh={refresh}
          lastChat={chatController.lastChat}
        />
        {state.activeDrawer === "settings" ? <SkillPanel /> : null}
      </SlideOver>

      <ExtensionDrawers
        view={extensionView}
        onClose={closeDrawer}
        showModelReasoning={snapshot.runtimeSettings?.settings?.show_model_reasoning === true}
      />

      <SlideOver open={state.activeDrawer === "memory"} title="学习成果" onClose={closeDrawer}>
        <MemoryPanel
          memoryStatus={snapshot.memoryStatus}
          controller={memoryController}
          sessionSummary={learningView.sessionSummary}
          onContinueCurrent={closeDrawer}
          onArchiveAndNew={() => {
            if (!learningView.sessionId) return;
            requestArchiveSession(learningView.sessionId);
          }}
        />
      </SlideOver>

      <SlideOver open={state.activeDrawer === "sources"} title="资料与来源" onClose={closeDrawer}>
        <SourcesPanel
          key={sourcesInitialTab}
          initialTab={sourcesInitialTab}
          lastChat={chatController.lastChat}
          ragSearch={ragController.result}
          isSearching={ragController.isSearching}
          knowledgeBase={uploadController.documents}
          sessionId={learningView.sessionId}
          onDeleteDocument={(documentId) => {
            if (window.confirm("确定从长期资料中删除这个文档及其索引片段吗？")) {
              void uploadController.removeDocument(documentId);
            }
          }}
          onRebuildKnowledge={() => requestUpload("rebuild")}
        />
      </SlideOver>

      <GlobalNotices
        apiError={snapshot.error}
        operationError={ui.operationError}
        partialErrors={partialErrors}
        tokenRequired={tokenRequired}
        onRetryApi={() => void refresh()}
        onOpenSettings={() => openDrawer("settings")}
        onDismissOperationError={() => ui.setOperationError("")}
      />
      <WorkspaceTransitionDialog
        notice={transitionGuard.notice}
        onCancel={transitionGuard.cancel}
        onConfirm={transitionGuard.confirm}
      />
    </AppShell>
    </ThemeContext.Provider>
    </ReadingWorkspaceProvider>
  );
}
