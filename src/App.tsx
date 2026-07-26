import {useCallback, useEffect, useMemo, useState, type ReactNode} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Avatar} from '@astryxdesign/core/Avatar';
import {Badge} from '@astryxdesign/core/Badge';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {Card} from '@astryxdesign/core/Card';
import {Center} from '@astryxdesign/core/Center';
import {Dialog, DialogHeader} from '@astryxdesign/core/Dialog';
import {Grid} from '@astryxdesign/core/Grid';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {
  Layout,
  LayoutContent,
  LayoutFooter,
} from '@astryxdesign/core/Layout';
import {NumberInput} from '@astryxdesign/core/NumberInput';
import {Pagination} from '@astryxdesign/core/Pagination';
import {ProgressBar} from '@astryxdesign/core/ProgressBar';
import {Selector} from '@astryxdesign/core/Selector';
import {
  SideNav,
  SideNavHeading,
  SideNavItem,
  SideNavSection,
} from '@astryxdesign/core/SideNav';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Table, pixel, proportional} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {Text} from '@astryxdesign/core/Text';
import {TextArea} from '@astryxdesign/core/TextArea';
import {TextInput} from '@astryxdesign/core/TextInput';
import {VStack} from '@astryxdesign/core/VStack';

type DashboardView = 'overview' | 'members' | 'moderation' | 'notice' | 'audit';
type ModerationAction =
  | 'warn'
  | 'timeout'
  | 'untimeout'
  | 'kick'
  | 'ban'
  | 'unban'
  | 'purge';

interface AuthUser {
  id: string;
  username: string;
  display_name: string;
  avatar_url: string | null;
}

interface AuthState {
  configured: boolean;
  authenticated: boolean;
  user: AuthUser | null;
  csrf_token: string | null;
}

interface ServerSummary {
  id: string;
  name: string;
  ownerId: string;
  ownerName: string;
  memberCount: number;
}

interface ServerApiSummary {
  id: string;
  name: string;
  owner_id: string;
  owner_name: string;
  member_count: number;
}

interface MemberRow extends Record<string, unknown> {
  id: string;
  member: string;
  username: string;
  avatarUrl: string;
  status: string;
  isMember: boolean;
  isOwner: boolean;
  messages: number;
  gifs: number;
  removed: number;
  warnings: number;
  lastActive: string;
}

interface ActionRow extends Record<string, unknown> {
  id: string;
  action: string;
  target: string;
  moderator: string;
  reason: string;
  createdAt: string;
}

interface ChannelRow extends Record<string, unknown> {
  id: string;
  channel: string;
  cooldown: string;
}

interface ChannelOption {
  id: string;
  name: string;
}

interface DashboardData {
  server: ServerSummary;
  registeredCommands: string[];
  summary: {
    totalMembers: number;
    activeMembers: number;
    messages: number;
    gifs: number;
    gifsRemoved: number;
    warnings: number;
    moderationActions: number;
    slowmodeChannels: number;
  };
  members: MemberRow[];
  moderationActions: ActionRow[];
  slowmodeChannels: ChannelRow[];
  channels: ChannelOption[];
  noticeDraft: {
    message: string;
    updatedAt: string;
  } | null;
  noticeProgress: NoticeProgress;
}

interface NoticeProgress {
  status: 'idle' | 'running' | 'complete' | 'failed' | 'cancelled';
  total: number;
  attempted: number;
  sent: number;
  failed: number;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
}

interface ApiMember {
  id: string;
  username: string;
  display_name: string;
  avatar_url: string;
  is_owner: boolean;
  is_member: boolean;
  messages: number;
  gifs: number;
  gifs_removed: number;
  warnings: number;
  last_active: string | null;
}

interface ApiAction {
  id: number;
  action: string;
  target_name: string;
  moderator_name: string;
  reason: string;
  created_at: string;
}

interface ApiDashboard {
  server: ServerApiSummary;
  registered_commands: string[];
  summary: {
    total_members: number;
    active_members: number;
    messages: number;
    gifs: number;
    gifs_removed: number;
    warnings: number;
    moderation_actions: number;
    slowmode_channels: number;
  };
  members: ApiMember[];
  moderation_actions: ApiAction[];
  slowmode_channels: Array<{id: string; name: string; cooldown_seconds: number}>;
  channels: ChannelOption[];
  notice_draft: {
    message: string;
    updated_at: string;
  } | null;
  notice_progress: NoticeProgress;
}

const memberColumns: TableColumn<MemberRow>[] = [
  {
    key: 'member',
    header: 'Member',
    width: proportional(2),
    renderCell: member => (
      <HStack gap={3} vAlign="center">
        <Avatar src={member.avatarUrl} name={member.member} size="md" />
        <VStack gap={0}>
          <Text weight="medium">{member.member}</Text>
          <Text type="supporting" color="secondary">@{member.username}</Text>
        </VStack>
      </HStack>
    ),
  },
  {
    key: 'status',
    header: 'Role',
    width: pixel(110),
    renderCell: member => member.isOwner
      ? <Badge variant="purple" label="Owner" />
      : member.isMember
        ? <Text type="supporting">Member</Text>
        : <Badge variant="warning" label="Left server" />,
  },
  {key: 'messages', header: 'Messages', width: pixel(110), align: 'end'},
  {key: 'gifs', header: 'GIFs', width: pixel(80), align: 'end'},
  {key: 'removed', header: 'Removed', width: pixel(90), align: 'end'},
  {
    key: 'warnings',
    header: 'Warnings',
    width: pixel(90),
    align: 'end',
    renderCell: member => member.warnings
      ? <Badge variant="warning" label={member.warnings} />
      : <Text color="secondary">0</Text>,
  },
  {key: 'lastActive', header: 'Last active', width: pixel(190)},
];

const actionColumns: TableColumn<ActionRow>[] = [
  {key: 'action', header: 'Action', width: pixel(120)},
  {key: 'target', header: 'Target', width: proportional(1)},
  {key: 'moderator', header: 'Moderator', width: proportional(1)},
  {key: 'reason', header: 'Reason', width: proportional(2)},
  {key: 'createdAt', header: 'Date', width: pixel(190)},
];

const channelColumns: TableColumn<ChannelRow>[] = [
  {key: 'channel', header: 'Channel', width: proportional(1)},
  {key: 'cooldown', header: 'Cooldown', width: pixel(160)},
];

const actionOptions = [
  {value: 'warn', label: 'Warn member'},
  {value: 'timeout', label: 'Timeout member'},
  {value: 'untimeout', label: 'Remove timeout'},
  {value: 'kick', label: 'Kick member'},
  {value: 'ban', label: 'Ban member'},
  {value: 'unban', label: 'Unban user'},
  {value: 'purge', label: 'Purge messages'},
];

const pageDetails: Record<DashboardView, {title: string; description: string}> = {
  overview: {
    title: 'Overview',
    description: 'Live community health, activity, and moderation signals.',
  },
  members: {
    title: 'Members',
    description: 'Search member profiles and review server-level activity.',
  },
  moderation: {
    title: 'Moderation',
    description: 'Run protected Discord moderation actions as a verified administrator.',
  },
  notice: {
    title: 'Notices',
    description: 'Compose, preview, and deliver server-wide direct messages.',
  },
  audit: {
    title: 'Audit log',
    description: 'Review recent actions and GIF slowmode configuration.',
  },
};

function viewFromLocation(): DashboardView {
  const candidate = window.location.hash.slice(1);
  return candidate in pageDetails ? candidate as DashboardView : 'overview';
}

function formatTimestamp(value: string | null): string {
  if (!value) {
    return 'Never';
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value));
}

function formatCooldown(seconds: number): string {
  if (seconds % 60 === 0) {
    const minutes = seconds / 60;
    return `${minutes} minute${minutes === 1 ? '' : 's'}`;
  }
  return `${seconds} second${seconds === 1 ? '' : 's'}`;
}

function mapServer(server: ServerApiSummary): ServerSummary {
  return {
    id: server.id,
    name: server.name,
    ownerId: server.owner_id,
    ownerName: server.owner_name,
    memberCount: server.member_count,
  };
}

function mapDashboard(payload: ApiDashboard): DashboardData {
  return {
    server: mapServer(payload.server),
    registeredCommands: payload.registered_commands,
    summary: {
      totalMembers: payload.summary.total_members,
      activeMembers: payload.summary.active_members,
      messages: payload.summary.messages,
      gifs: payload.summary.gifs,
      gifsRemoved: payload.summary.gifs_removed,
      warnings: payload.summary.warnings,
      moderationActions: payload.summary.moderation_actions,
      slowmodeChannels: payload.summary.slowmode_channels,
    },
    members: payload.members.map(member => ({
      id: member.id,
      member: member.display_name,
      username: member.username,
      avatarUrl: member.avatar_url,
      status: member.is_owner ? 'Owner' : member.is_member ? 'Member' : 'Left server',
      isMember: member.is_member,
      isOwner: member.is_owner,
      messages: member.messages,
      gifs: member.gifs,
      removed: member.gifs_removed,
      warnings: member.warnings,
      lastActive: formatTimestamp(member.last_active),
    })),
    moderationActions: payload.moderation_actions.map(action => ({
      id: String(action.id),
      action: action.action,
      target: action.target_name,
      moderator: action.moderator_name,
      reason: action.reason,
      createdAt: formatTimestamp(action.created_at),
    })),
    slowmodeChannels: payload.slowmode_channels.map(channel => ({
      id: channel.id,
      channel: `#${channel.name}`,
      cooldown: formatCooldown(channel.cooldown_seconds),
    })),
    channels: payload.channels,
    noticeDraft: payload.notice_draft
      ? {
          message: payload.notice_draft.message,
          updatedAt: payload.notice_draft.updated_at,
        }
      : null,
    noticeProgress: payload.notice_progress,
  };
}

function MetricCard({label, value, supporting}: {label: string; value: number; supporting: string}) {
  return (
    <Card>
      <VStack gap={2}>
        <Text type="supporting">{label}</Text>
        <Text type="display-3" hasTabularNumbers>
          {value.toLocaleString()}
        </Text>
        <Text type="supporting" color="secondary">
          {supporting}
        </Text>
      </VStack>
    </Card>
  );
}

function Overview({dashboard}: {dashboard: DashboardData}) {
  const removalRate = dashboard.summary.gifs
    ? Math.round((dashboard.summary.gifsRemoved / dashboard.summary.gifs) * 100)
    : 0;
  return (
    <VStack gap={8}>
      <Grid columns={{minWidth: 210, max: 4, repeat: 'fit'}} gap={4}>
        <MetricCard
          label="Community"
          value={dashboard.summary.totalMembers}
          supporting={`${dashboard.summary.activeMembers.toLocaleString()} active in 30 days`}
        />
        <MetricCard
          label="Messages tracked"
          value={dashboard.summary.messages}
          supporting="Since statistics were enabled"
        />
        <MetricCard
          label="GIF traffic"
          value={dashboard.summary.gifs}
          supporting={`${removalRate}% removed by slowmode`}
        />
        <MetricCard
          label="Moderation"
          value={dashboard.summary.moderationActions}
          supporting={`${dashboard.summary.warnings.toLocaleString()} warnings issued`}
        />
      </Grid>

      <Grid columns={{minWidth: 320, max: 2, repeat: 'fit'}} gap={4}>
        <Card>
          <VStack gap={4}>
            <Heading level={3}>Server snapshot</Heading>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Owner</Text>
              <Text weight="medium">{dashboard.server.ownerName}</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Connected members</Text>
              <Text hasTabularNumbers>{dashboard.server.memberCount.toLocaleString()}</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">GIF slowmode channels</Text>
              <Text hasTabularNumbers>{dashboard.summary.slowmodeChannels}</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Slash commands</Text>
              <Text hasTabularNumbers>{dashboard.registeredCommands.length} registered</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Bot connection</Text>
              <HStack gap={2} vAlign="center">
                <StatusDot variant="success" label="Connected" isPulsing />
                <Text>Connected</Text>
              </HStack>
            </HStack>
          </VStack>
        </Card>
        <Card variant="muted">
          <VStack gap={4}>
            <Heading level={3}>Protection summary</Heading>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">GIFs removed</Text>
              <Text hasTabularNumbers>{dashboard.summary.gifsRemoved.toLocaleString()}</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Removal rate</Text>
              <Text hasTabularNumbers>{removalRate}%</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Warnings on record</Text>
              <Text hasTabularNumbers>{dashboard.summary.warnings.toLocaleString()}</Text>
            </HStack>
            <HStack hAlign="between" vAlign="center">
              <Text color="secondary">Slowmode coverage</Text>
              <Text>{dashboard.summary.slowmodeChannels ? 'Configured' : 'Not configured'}</Text>
            </HStack>
          </VStack>
        </Card>
      </Grid>

      <VStack gap={3}>
        <HStack hAlign="between" vAlign="center" wrap="wrap">
          <Heading level={3}>Most active members</Heading>
          <Text type="supporting">Top 8 by tracked messages</Text>
        </HStack>
        <Table<MemberRow>
          data={dashboard.members.slice(0, 8)}
          columns={memberColumns}
          idKey="id"
          density="compact"
          dividers="rows"
          hasHover
          textOverflow="truncate"
        />
      </VStack>

      <VStack gap={3}>
        <HStack hAlign="between" vAlign="center" wrap="wrap">
          <Heading level={3}>Recent moderation</Heading>
          <Text type="supporting">Latest recorded actions</Text>
        </HStack>
        {dashboard.moderationActions.length ? (
          <Table<ActionRow>
            data={dashboard.moderationActions.slice(0, 8)}
            columns={actionColumns}
            idKey="id"
            density="compact"
            dividers="rows"
            hasHover
            textOverflow="truncate"
          />
        ) : (
          <Text color="secondary">No moderation actions recorded yet.</Text>
        )}
      </VStack>
    </VStack>
  );
}

function MembersView({dashboard}: {dashboard: DashboardData}) {
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const currentMembers = dashboard.members.filter(member => member.isMember);
  const warnedMembers = dashboard.members.filter(member => member.warnings > 0);
  const filteredMembers = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    if (!query) {
      return dashboard.members;
    }
    return dashboard.members.filter(member =>
      `${member.member} ${member.username}`.toLocaleLowerCase().includes(query),
    );
  }, [dashboard.members, search]);
  const totalPages = Math.max(1, Math.ceil(filteredMembers.length / pageSize));
  const currentPage = Math.min(page, totalPages);
  const visibleMembers = filteredMembers.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize,
  );

  useEffect(() => {
    setPage(1);
  }, [dashboard.server.id, search]);

  return (
    <VStack gap={6}>
      <HStack hAlign="between" vAlign="end" wrap="wrap" gap={4}>
        <VStack gap={1}>
          <Heading level={2}>Member directory</Heading>
          <Text type="supporting">
            Profiles and activity for everyone tracked in {dashboard.server.name}
          </Text>
        </VStack>
        <VStack width={320}>
          <TextInput
            label="Search members"
            value={search}
            onChange={setSearch}
            placeholder="Name or username"
            hasClear
          />
        </VStack>
      </HStack>

      <Grid columns={{minWidth: 210, max: 3, repeat: 'fit'}} gap={4}>
        <MetricCard
          label="Current members"
          value={currentMembers.length}
          supporting={`${dashboard.summary.activeMembers.toLocaleString()} active in the last 30 days`}
        />
        <MetricCard
          label="Tracked profiles"
          value={dashboard.members.length}
          supporting={`${filteredMembers.length.toLocaleString()} match the current search`}
        />
        <MetricCard
          label="Members with warnings"
          value={warnedMembers.length}
          supporting={`${dashboard.summary.warnings.toLocaleString()} warnings on record`}
        />
      </Grid>

      <Table<MemberRow>
        data={visibleMembers}
        columns={memberColumns}
        idKey="id"
        density="balanced"
        dividers="rows"
        hasHover
        verticalAlign="middle"
        textOverflow="truncate"
      />
      {filteredMembers.length > pageSize ? (
        <Pagination
          page={currentPage}
          onChange={setPage}
          totalItems={filteredMembers.length}
          pageSize={pageSize}
          pageSizeOptions={[25, 50, 100]}
          onPageSizeChange={setPageSize}
          variant="count"
          label="Member directory pages"
        />
      ) : null}
    </VStack>
  );
}

function AuditView({dashboard}: {dashboard: DashboardData}) {
  return (
    <VStack gap={8}>
      <VStack gap={3}>
        <HStack hAlign="between" vAlign="center" wrap="wrap">
          <VStack gap={1}>
            <Heading level={2}>Moderation audit log</Heading>
            <Text type="supporting">Latest 100 actions from Discord and this dashboard</Text>
          </VStack>
          <Text type="supporting">
            {dashboard.summary.moderationActions.toLocaleString()} total actions
          </Text>
        </HStack>
        {dashboard.moderationActions.length ? (
          <Table<ActionRow>
            data={dashboard.moderationActions}
            columns={actionColumns}
            idKey="id"
            density="compact"
            dividers="rows"
            hasHover
            textOverflow="truncate"
          />
        ) : (
          <Text color="secondary">No moderation actions recorded yet.</Text>
        )}
      </VStack>
      <VStack gap={3}>
        <Heading level={3}>GIF slowmode configuration</Heading>
        {dashboard.slowmodeChannels.length ? (
          <Table<ChannelRow>
            data={dashboard.slowmodeChannels}
            columns={channelColumns}
            idKey="id"
            density="compact"
            dividers="rows"
          />
        ) : (
          <Text color="secondary">No channels have GIF slowmode enabled.</Text>
        )}
      </VStack>
    </VStack>
  );
}

function NoticeView({
  dashboard,
  csrfToken,
  onComplete,
}: {
  dashboard: DashboardData;
  csrfToken: string;
  onComplete: () => Promise<void>;
}) {
  const [message, setMessage] = useState(dashboard.noticeDraft?.message ?? '');
  const [progress, setProgress] = useState(dashboard.noticeProgress);
  const [isConfirming, setIsConfirming] = useState(false);
  const [result, setResult] = useState<{
    status: 'success' | 'error';
    title: string;
    message: string;
  } | null>(null);
  const recipientCount = dashboard.members.filter(member => member.isMember).length;
  const isTooLong = message.length > 4000;
  const canSave = Boolean(message.trim()) && !isTooLong;
  const savedMessage = dashboard.noticeDraft?.message ?? '';
  const hasUnsavedChanges = message.trim() !== savedMessage;
  const isSending = progress.status === 'running';
  const canSend = Boolean(dashboard.noticeDraft) && !hasUnsavedChanges && !isSending;

  useEffect(() => {
    if (!isSending) {
      return;
    }

    let isCancelled = false;
    const pollProgress = async () => {
      try {
        const response = await fetch(
          `/api/servers/${dashboard.server.id}/notice/progress`,
        );
        if (!response.ok) {
          throw new Error(await response.text());
        }
        const nextProgress: NoticeProgress = await response.json();
        if (isCancelled) {
          return;
        }
        setProgress(nextProgress);
        if (nextProgress.status !== 'running') {
          await onComplete();
        }
      } catch (pollError) {
        if (!isCancelled) {
          setResult({
            status: 'error',
            title: 'Progress unavailable',
            message: pollError instanceof Error ? pollError.message : 'Could not load notice progress.',
          });
        }
      }
    };

    void pollProgress();
    const interval = window.setInterval(() => void pollProgress(), 750);
    return () => {
      isCancelled = true;
      window.clearInterval(interval);
    };
  }, [dashboard.server.id, isSending, onComplete]);

  const saveDraft = useCallback(async () => {
    setResult(null);
    try {
      const response = await fetch(`/api/servers/${dashboard.server.id}/notice`, {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrfToken,
        },
        body: JSON.stringify({message}),
      });
      if (!response.ok) {
        setResult({
          status: 'error',
          title: 'Could not save draft',
          message: await response.text(),
        });
        return;
      }
      const payload: {message: string} = await response.json();
      setResult({status: 'success', title: 'Draft saved', message: payload.message});
      await onComplete();
    } catch {
      setResult({
        status: 'error',
        title: 'Could not save draft',
        message: 'Could not reach the local dashboard server.',
      });
    }
  }, [csrfToken, dashboard.server.id, message, onComplete]);

  const sendNotice = useCallback(async () => {
    setResult(null);
    try {
      const response = await fetch(`/api/servers/${dashboard.server.id}/notice/send`, {
        method: 'POST',
        headers: {'X-CSRF-Token': csrfToken},
      });
      if (!response.ok) {
        setResult({
          status: 'error',
          title: 'Could not start delivery',
          message: await response.text(),
        });
        setIsConfirming(false);
        return;
      }
      const payload: {message: string; progress: NoticeProgress} = await response.json();
      setProgress(payload.progress);
      setResult({status: 'success', title: 'Delivery started', message: payload.message});
      setIsConfirming(false);
    } catch {
      setResult({
        status: 'error',
        title: 'Could not start delivery',
        message: 'Could not reach the local dashboard server.',
      });
      setIsConfirming(false);
    }
  }, [csrfToken, dashboard.server.id]);

  const progressVariant = progress.status === 'complete'
    ? 'success'
    : progress.status === 'failed'
      ? 'error'
      : progress.status === 'cancelled'
        ? 'warning'
        : 'accent';

  return (
    <VStack gap={6}>
      <HStack hAlign="between" vAlign="end" wrap="wrap" gap={4}>
        <VStack gap={1}>
          <Heading level={2}>Server notice</Heading>
          <Text type="supporting">
            Compose once, then send from this page or with <Text type="code">/notice</Text> in Discord.
          </Text>
        </VStack>
        <Text type="supporting">
          Audience: {recipientCount.toLocaleString()} current non-bot member(s)
        </Text>
      </HStack>

      <Grid columns={{minWidth: 320, max: 2, repeat: 'fit'}} gap={6}>
        <VStack gap={4}>
          <TextArea
            label="Notice message"
            description="Discord Markdown is supported. The saved draft is specific to this server."
            value={message}
            onChange={value => {
              setMessage(value);
              setResult(null);
            }}
            placeholder="Write the announcement members should receive…"
            rows={12}
            maxLength={4000}
            status={isTooLong ? {type: 'error', message: 'Shorten the message before saving.'} : undefined}
            isRequired
          />

          {result ? (
            <Banner
              status={result.status}
              title={result.title}
              description={result.message}
            />
          ) : null}

          <HStack hAlign="end">
            <Button
              label="Save notice draft"
              variant="primary"
              isDisabled={!canSave}
              clickAction={saveDraft}
            />
          </HStack>
        </VStack>

        <VStack gap={3}>
          <HStack hAlign="between" vAlign="center">
            <Heading level={4}>DM preview</Heading>
            <Text type="supporting">Embed</Text>
          </HStack>
          <Card>
            <VStack gap={4}>
              <VStack gap={1}>
                <Text type="supporting" color="accent">GIF Slowmode</Text>
                <Heading level={3}>Notice from {dashboard.server.name}:</Heading>
              </VStack>
              {message.trim() ? (
                <VStack gap={0}>
                  {message.split('\n').map((line, index) => (
                    <Text key={`${index}-${line}`} display="block">
                      {line || '\u00a0'}
                    </Text>
                  ))}
                </VStack>
              ) : (
                <Text color="secondary">Your notice will appear here.</Text>
              )}
              <Text type="supporting" color="secondary">Server notice · Sent just now</Text>
            </VStack>
          </Card>
          <Text type="supporting">
            {dashboard.noticeDraft
              ? `Last saved ${formatTimestamp(dashboard.noticeDraft.updatedAt)}`
              : 'No notice has been saved for this server yet.'}
          </Text>
        </VStack>
      </Grid>

      <VStack gap={4}>
        <HStack hAlign="between" vAlign="center" wrap="wrap" gap={3}>
          <VStack gap={1}>
            <Heading level={3}>Delivery</Heading>
            <Text type="supporting">
              Discord rate limits are respected while progress updates live.
            </Text>
          </VStack>
          <Button
            label={`Send notice to ${recipientCount.toLocaleString()} members`}
            variant="primary"
            isDisabled={!canSend}
            isLoading={isSending}
            onClick={() => setIsConfirming(true)}
          />
        </HStack>

        {!dashboard.noticeDraft ? (
          <Banner
            status="info"
            title="Save a draft first"
            description="A saved notice is required before delivery can start."
          />
        ) : hasUnsavedChanges ? (
          <Banner
            status="warning"
            title="Unsaved notice changes"
            description="Save the current message before sending so the preview and delivered embed match."
          />
        ) : null}

        {progress.status !== 'idle' ? (
          <VStack gap={4}>
            <ProgressBar
              label="Notice delivery progress"
              value={progress.attempted}
              max={Math.max(progress.total, 1)}
              variant={progressVariant}
              hasValueLabel
              formatValueLabel={(value, max) => `${value.toLocaleString()} of ${max.toLocaleString()}`}
            />
            <Grid columns={{minWidth: 180, max: 3, repeat: 'fit'}} gap={4}>
              <MetricCard label="Attempted" value={progress.attempted} supporting="DM requests completed" />
              <MetricCard label="Delivered" value={progress.sent} supporting="Members reached" />
              <MetricCard label="Failed" value={progress.failed} supporting="Usually closed DMs" />
            </Grid>
            {progress.status === 'complete' ? (
              <Banner
                status="success"
                title="Notice delivery complete"
                description={`${progress.sent.toLocaleString()} delivered · ${progress.failed.toLocaleString()} failed`}
              />
            ) : progress.status === 'failed' ? (
              <Banner
                status="error"
                title="Notice delivery stopped"
                description={progress.error || 'An unexpected delivery error occurred.'}
              />
            ) : null}
          </VStack>
        ) : null}
      </VStack>

      <Dialog
        isOpen={isConfirming}
        onOpenChange={setIsConfirming}
        width={520}
        purpose="required">
        <Layout
          header={
            <DialogHeader
              title="Send server notice?"
              subtitle="This action will DM every current human member"
              onOpenChange={setIsConfirming}
            />
          }
          content={
            <LayoutContent padding={4}>
              <VStack gap={3}>
                <Text>
                  Send <Text type="inherit" weight="semibold">Notice from {dashboard.server.name}:</Text>{' '}
                  to {recipientCount.toLocaleString()} member(s)?
                </Text>
                <Text color="secondary">
                  Delivery cannot be recalled. Members with closed DMs will appear as failed.
                </Text>
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack gap={2} hAlign="end" padding={4}>
                <Button label="Cancel" variant="secondary" onClick={() => setIsConfirming(false)} />
                <Button label="Send notice" variant="primary" clickAction={sendNotice} />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>
    </VStack>
  );
}

function ModerationPanel({
  dashboard,
  csrfToken,
  onComplete,
}: {
  dashboard: DashboardData;
  csrfToken: string;
  onComplete: () => Promise<void>;
}) {
  const [action, setAction] = useState<ModerationAction>('warn');
  const [memberId, setMemberId] = useState('');
  const [channelId, setChannelId] = useState('');
  const [unbanUserId, setUnbanUserId] = useState('');
  const [reason, setReason] = useState('');
  const [amount, setAmount] = useState(10);
  const [isConfirming, setIsConfirming] = useState(false);
  const [result, setResult] = useState<{status: 'success' | 'error'; message: string} | null>(null);

  const memberOptions = dashboard.members
    .filter(member => member.isMember && !member.isOwner)
    .map(member => ({value: member.id, label: member.member}));
  const channelOptions = dashboard.channels.map(channel => ({
    value: channel.id,
    label: `#${channel.name}`,
  }));
  const selectedMember = dashboard.members.find(member => member.id === memberId);
  const selectedChannel = dashboard.channels.find(channel => channel.id === channelId);
  const needsMember = !['unban', 'purge'].includes(action);
  const needsAmount = action === 'timeout' || action === 'purge';
  const isDestructive = ['kick', 'ban', 'purge'].includes(action);
  const actionLabel = actionOptions.find(option => option.value === action)?.label ?? action;
  const targetLabel = action === 'purge'
    ? selectedChannel ? `#${selectedChannel.name}` : 'No channel selected'
    : action === 'unban'
      ? unbanUserId || 'No user ID entered'
      : selectedMember?.member ?? 'No member selected';
  const canSubmit = action === 'purge'
    ? Boolean(channelId)
    : action === 'unban'
      ? /^\d+$/.test(unbanUserId)
      : Boolean(memberId);

  const submitAction = useCallback(async () => {
    setResult(null);
    const response = await fetch(`/api/servers/${dashboard.server.id}/moderation`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrfToken,
      },
      body: JSON.stringify({
        action,
        user_id: action === 'unban' ? unbanUserId : memberId,
        channel_id: channelId,
        amount,
        reason,
      }),
    });
    if (!response.ok) {
      const message = await response.text();
      setResult({status: 'error', message});
      setIsConfirming(false);
      return;
    }
    const payload: {message: string} = await response.json();
    setResult({status: 'success', message: payload.message});
    setIsConfirming(false);
    setReason('');
    await onComplete();
  }, [action, amount, channelId, csrfToken, dashboard.server.id, memberId, onComplete, reason, unbanUserId]);

  return (
    <VStack gap={5}>
      <VStack gap={1}>
        <Heading level={2}>Quick moderation</Heading>
        <Text type="supporting">
          Actions run immediately through the connected bot.
        </Text>
      </VStack>

      <Banner
        status="info"
        title="Administrator verified"
        description="Every action is authorized against Discord and attributed to your signed-in account."
      />

      <Selector
        label="Action"
        options={actionOptions}
        value={action}
        onChange={value => {
          setAction(value as ModerationAction);
          setResult(null);
        }}
      />

      {needsMember ? (
        <Selector
          label="Member"
          options={memberOptions}
          value={memberId}
          onChange={setMemberId}
          placeholder="Choose a member"
          hasSearch
        />
      ) : null}

      {action === 'unban' ? (
        <TextInput
          label="Discord user ID"
          value={unbanUserId}
          onChange={setUnbanUserId}
          placeholder="123456789012345678"
          isRequired
        />
      ) : null}

      {action === 'purge' ? (
        <Selector
          label="Channel"
          options={channelOptions}
          value={channelId}
          onChange={setChannelId}
          placeholder="Choose a text channel"
          hasSearch
        />
      ) : null}

      {needsAmount ? (
        <NumberInput
          label={action === 'timeout' ? 'Timeout length' : 'Messages to delete'}
          value={amount}
          onChange={setAmount}
          min={1}
          max={action === 'timeout' ? 40320 : 100}
          units={action === 'timeout' ? 'minutes' : 'messages'}
          isIntegerOnly
        />
      ) : null}

      <TextInput
        label="Reason"
        value={reason}
        onChange={setReason}
        placeholder="No reason provided"
        isOptional
      />

      {result ? (
        <Banner
          status={result.status}
          title={result.status === 'success' ? 'Action completed' : 'Action failed'}
          description={result.message}
        />
      ) : null}

      <Button
        label={`Review ${actionLabel.toLocaleLowerCase()}`}
        variant={isDestructive ? 'destructive' : 'primary'}
        isDisabled={!canSubmit}
        onClick={() => setIsConfirming(true)}
        width="100%"
      />

      <Dialog
        isOpen={isConfirming}
        onOpenChange={setIsConfirming}
        width={440}
        purpose="form">
        <Layout
          header={
            <DialogHeader
              title={`Confirm ${actionLabel.toLocaleLowerCase()}`}
              subtitle="Review the target before continuing"
              onOpenChange={setIsConfirming}
            />
          }
          content={
            <LayoutContent padding={4}>
              <VStack gap={3}>
                <Text>
                  Run <Text type="inherit" weight="semibold">{actionLabel}</Text> against{' '}
                  <Text type="inherit" weight="semibold">{targetLabel}</Text>?
                </Text>
                {needsAmount ? (
                  <Text color="secondary">
                    Amount: {amount.toLocaleString()} {action === 'timeout' ? 'minutes' : 'messages'}
                  </Text>
                ) : null}
                <Text color="secondary">Reason: {reason || 'No reason provided'}</Text>
              </VStack>
            </LayoutContent>
          }
          footer={
            <LayoutFooter hasDivider>
              <HStack gap={2} hAlign="end" padding={4}>
                <Button
                  label="Cancel"
                  variant="secondary"
                  onClick={() => setIsConfirming(false)}
                />
                <Button
                  label={`Confirm ${actionLabel.toLocaleLowerCase()}`}
                  variant={isDestructive ? 'destructive' : 'primary'}
                  clickAction={submitAction}
                />
              </HStack>
            </LayoutFooter>
          }
        />
      </Dialog>
    </VStack>
  );
}

function DashboardNavItems({
  view,
  memberCount,
  isNoticeRunning,
  onNavigate,
}: {
  view: DashboardView;
  memberCount: number;
  isNoticeRunning: boolean;
  onNavigate: (view: DashboardView) => void;
}) {
  const item = (
    value: DashboardView,
    label: string,
    endContent?: ReactNode,
  ) => (
    <SideNavItem
      label={label}
      href={`#${value}`}
      isSelected={view === value}
      endContent={endContent}
      onClick={event => {
        event.preventDefault();
        onNavigate(value);
      }}
    />
  );

  return (
    <>
      <SideNavSection title="Workspace">
        {item('overview', 'Overview')}
        {item('members', 'Members', <Badge variant="neutral" label={memberCount} />)}
      </SideNavSection>
      <SideNavSection title="Operations">
        {item('moderation', 'Moderation')}
        {item(
          'notice',
          'Notices',
          isNoticeRunning ? <Badge variant="info" label="Sending" /> : undefined,
        )}
      </SideNavSection>
      <SideNavSection title="History">
        {item('audit', 'Audit log')}
      </SideNavSection>
    </>
  );
}

function DashboardNavigation({
  view,
  dashboard,
  onNavigate,
}: {
  view: DashboardView;
  dashboard: DashboardData | null;
  onNavigate: (view: DashboardView) => void;
}) {
  return (
    <SideNav
      header={
        <SideNavHeading
          heading="GIF Slowmode"
          superheading="Moderation dashboard"
          subheading={dashboard?.server.name ?? 'No server selected'}
        />
      }
      collapsible
      resizable={{
        defaultWidth: 260,
        minWidth: 220,
        maxWidth: 360,
        autoSaveId: 'gif-slowmode-navigation',
      }}>
      <DashboardNavItems
        view={view}
        memberCount={dashboard?.members.filter(member => member.isMember).length ?? 0}
        isNoticeRunning={dashboard?.noticeProgress.status === 'running'}
        onNavigate={onNavigate}
      />
    </SideNav>
  );
}

function AuthenticationScreen({
  auth,
  error,
  isLoading,
}: {
  auth: AuthState | null;
  error: string;
  isLoading: boolean;
}) {
  const oauthError = new URLSearchParams(window.location.search).get('auth_error');
  const oauthMessage = oauthError === 'access_denied'
    ? 'Discord authorization was cancelled. No dashboard access was granted.'
    : oauthError === 'discord_unavailable'
      ? 'Discord could not complete sign-in. Please try again.'
      : '';

  return (
    <AppShell height="fill" variant="wash" contentPadding={6}>
      <Center width="100%" height="100%">
        <VStack gap={5} width="100%" maxWidth={520}>
          <VStack gap={2}>
            <Text type="supporting" color="accent">GIF SLOWMODE</Text>
            <Heading level={1}>Administrator dashboard</Heading>
            <Text color="secondary">
              Sign in with Discord to manage servers where you are the owner or hold the
              Administrator permission.
            </Text>
          </VStack>

          <Card padding={8} width="100%">
            <VStack gap={5}>
              <VStack gap={2}>
                <HStack gap={2} vAlign="center">
                  <StatusDot
                    variant={error || oauthMessage ? 'error' : auth?.configured ? 'success' : 'neutral'}
                    label={isLoading ? 'Checking dashboard security' : 'Discord OAuth'}
                    isPulsing={isLoading}
                  />
                  <Heading level={3}>Continue with Discord</Heading>
                </HStack>
                <Text type="supporting">
                  GIF Slowmode requests only your basic profile and server list. Your Discord
                  access token stays on this server.
                </Text>
              </VStack>

              {error ? (
                <Banner status="error" title="Dashboard unavailable" description={error} />
              ) : oauthMessage ? (
                <Banner status="warning" title="Sign-in not completed" description={oauthMessage} />
              ) : auth && !auth.configured ? (
                <Banner
                  status="warning"
                  title="OAuth setup required"
                  description="Add the Discord client ID, client secret, and callback URL to .env, then restart the bot."
                />
              ) : null}

              <Button
                label="Sign in with Discord"
                variant="primary"
                size="lg"
                width="100%"
                isDisabled={isLoading || !auth?.configured}
                onClick={() => window.location.assign('/auth/login')}
              />

              <Text type="supporting" color="secondary">
                Access is checked again on every server API. Servers where you are not an
                administrator are never returned to this dashboard.
              </Text>
            </VStack>
          </Card>
        </VStack>
      </Center>
    </AppShell>
  );
}

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [servers, setServers] = useState<ServerSummary[]>([]);
  const [selectedServerId, setSelectedServerId] = useState('');
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [view, setView] = useState<DashboardView>(viewFromLocation);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState('');

  const markSignedOut = useCallback(() => {
    setAuth(current => current
      ? {...current, authenticated: false, user: null, csrf_token: null}
      : current);
    setServers([]);
    setSelectedServerId('');
    setDashboard(null);
  }, []);

  const loadServers = useCallback(async () => {
    const response = await fetch('/api/servers');
    if (response.status === 401) {
      markSignedOut();
      throw new Error('Your Discord session expired. Sign in again.');
    }
    if (!response.ok) {
      throw new Error(await response.text() || 'Could not load connected servers.');
    }
    const payload: {servers: ServerApiSummary[]} = await response.json();
    const nextServers = payload.servers.map(mapServer);
    setServers(nextServers);
    setSelectedServerId(current => (
      nextServers.some(server => server.id === current) ? current : nextServers[0]?.id || ''
    ));
  }, [markSignedOut]);

  const loadDashboard = useCallback(async (serverId: string) => {
    if (!serverId) {
      setDashboard(null);
      return;
    }
    const response = await fetch(`/api/servers/${serverId}/dashboard`);
    if (response.status === 401) {
      markSignedOut();
      throw new Error('Your Discord session expired. Sign in again.');
    }
    if (!response.ok) {
      throw new Error(await response.text() || 'Could not load that server dashboard.');
    }
    const payload: ApiDashboard = await response.json();
    setDashboard(mapDashboard(payload));
  }, [markSignedOut]);

  useEffect(() => {
    setIsLoading(true);
    setError('');
    fetch('/api/auth/me')
      .then(async response => {
        if (!response.ok) {
          throw new Error('Could not check dashboard authentication.');
        }
        setAuth(await response.json() as AuthState);
      })
      .catch(loadError => setError(
        loadError instanceof Error ? loadError.message : 'Authentication check failed.',
      ))
      .finally(() => setIsLoading(false));
  }, []);

  useEffect(() => {
    if (!auth?.authenticated) {
      return;
    }
    setIsLoading(true);
    setError('');
    loadServers()
      .catch(loadError => setError(loadError instanceof Error ? loadError.message : 'Load failed.'))
      .finally(() => setIsLoading(false));
  }, [auth?.authenticated, loadServers]);

  useEffect(() => {
    if (!selectedServerId) {
      return;
    }
    setIsLoading(true);
    setError('');
    loadDashboard(selectedServerId)
      .catch(loadError => setError(loadError instanceof Error ? loadError.message : 'Load failed.'))
      .finally(() => setIsLoading(false));
  }, [loadDashboard, selectedServerId]);

  const refresh = useCallback(async () => {
    setError('');
    try {
      await loadServers();
      await loadDashboard(selectedServerId);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Refresh failed.');
    }
  }, [loadDashboard, loadServers, selectedServerId]);

  const refreshDashboard = useCallback(async () => {
    await loadDashboard(selectedServerId);
  }, [loadDashboard, selectedServerId]);

  const logout = useCallback(async () => {
    const response = await fetch('/auth/logout', {
      method: 'POST',
      headers: {'X-CSRF-Token': auth?.csrf_token ?? ''},
    });
    if (!response.ok) {
      setError('Could not sign out.');
      return;
    }
    window.history.replaceState(null, '', '/');
    markSignedOut();
  }, [auth?.csrf_token, markSignedOut]);

  const navigate = useCallback((nextView: DashboardView) => {
    window.history.pushState(null, '', `#${nextView}`);
    setView(nextView);
  }, []);

  useEffect(() => {
    const handleNavigation = () => setView(viewFromLocation());
    window.addEventListener('popstate', handleNavigation);
    return () => window.removeEventListener('popstate', handleNavigation);
  }, []);

  const serverOptions = useMemo(
    () => servers.map(server => ({value: server.id, label: server.name})),
    [servers],
  );

  const currentPage = pageDetails[view];
  const currentMemberCount = dashboard?.members.filter(member => member.isMember).length ?? 0;
  const isNoticeRunning = dashboard?.noticeProgress.status === 'running';

  if (!auth?.authenticated || !auth.csrf_token) {
    return <AuthenticationScreen auth={auth} error={error} isLoading={isLoading} />;
  }

  // Responsive contract:
  //   Desktop: resizable/collapsible page navigation plus full-width page content.
  //   Mobile: AppShell moves navigation into its drawer; dashboard grids auto-fit.
  return (
    <AppShell
      height="fill"
      variant="elevated"
      contentPadding={0}
      sideNav={
        <DashboardNavigation
          view={view}
          dashboard={dashboard}
          onNavigate={navigate}
        />
      }
      mobileNav={{
        hasToggle: true,
        content: (
          <DashboardNavItems
            view={view}
            memberCount={currentMemberCount}
            isNoticeRunning={isNoticeRunning}
            onNavigate={navigate}
          />
        ),
      }}>
      <Layout
        height="fill"
        content={
          <LayoutContent padding={6} label="Moderation dashboard">
            <VStack gap={6}>
              <HStack gap={6} hAlign="between" vAlign="center" wrap="wrap">
                <VStack gap={1}>
                  <Heading level={1}>{currentPage.title}</Heading>
                  <HStack gap={2} vAlign="center">
                    <StatusDot
                      variant={error ? 'error' : 'success'}
                      label={error ? 'Dashboard connection error' : 'Bot connected'}
                      isPulsing={!error}
                    />
                    <Text type="supporting">
                      {error
                        ? 'Connection problem'
                        : dashboard
                          ? `${dashboard.server.name} · ${currentPage.description}`
                          : currentPage.description}
                    </Text>
                  </HStack>
                </VStack>
                <HStack gap={3} vAlign="end" wrap="wrap">
                  {auth.user ? (
                    <HStack gap={3} vAlign="center">
                      <Avatar
                        src={auth.user.avatar_url ?? undefined}
                        name={auth.user.display_name}
                        size="md"
                      />
                      <VStack gap={0}>
                        <Text weight="medium">{auth.user.display_name}</Text>
                        <Text type="supporting" color="secondary">@{auth.user.username}</Text>
                      </VStack>
                    </HStack>
                  ) : null}
                  <VStack width={320}>
                    <Selector
                      label="Server"
                      options={serverOptions}
                      value={selectedServerId}
                      onChange={setSelectedServerId}
                      placeholder="Choose a server"
                      hasSearch={serverOptions.length > 8}
                      isDisabled={serverOptions.length === 0}
                    />
                  </VStack>
                  <Button
                    label="Refresh dashboard"
                    variant="secondary"
                    clickAction={refresh}
                    isLoading={isLoading}
                  />
                  <Button
                    label="Sign out"
                    variant="ghost"
                    clickAction={logout}
                  />
                </HStack>
              </HStack>

              {error ? <Banner status="error" title="Dashboard unavailable" description={error} /> : null}
              {!error && !isLoading && servers.length === 0 ? (
                <Banner
                  status="info"
                  title="No administrator dashboards"
                  description="The bot is not connected to a server where your Discord account is the owner or has Administrator permission."
                />
              ) : null}

              {dashboard ? (
                <VStack gap={6}>
                  {view === 'overview' ? <Overview dashboard={dashboard} /> : null}
                  {view === 'members' ? <MembersView dashboard={dashboard} /> : null}
                  {view === 'moderation' ? (
                    <Grid columns={{minWidth: 380, max: 2, repeat: 'fit'}} gap={8}>
                      <ModerationPanel
                        key={dashboard.server.id}
                        dashboard={dashboard}
                        csrfToken={auth.csrf_token}
                        onComplete={refreshDashboard}
                      />
                      <VStack gap={5}>
                        <VStack gap={1}>
                          <Heading level={2}>Moderation safeguards</Heading>
                          <Text type="supporting">Checks applied before actions reach Discord</Text>
                        </VStack>
                        <Card variant="muted">
                          <VStack gap={4}>
                            <HStack hAlign="between" vAlign="center">
                              <Text color="secondary">Discord administrator</Text>
                              <StatusDot variant="success" label="Verified" />
                            </HStack>
                            <HStack hAlign="between" vAlign="center">
                              <Text color="secondary">Bot role hierarchy</Text>
                              <Text weight="medium">Enforced</Text>
                            </HStack>
                            <HStack hAlign="between" vAlign="center">
                              <Text color="secondary">Audit recording</Text>
                              <Text weight="medium">Enabled</Text>
                            </HStack>
                            <HStack hAlign="between" vAlign="center">
                              <Text color="secondary">Actions recorded</Text>
                              <Text hasTabularNumbers>{dashboard.summary.moderationActions}</Text>
                            </HStack>
                          </VStack>
                        </Card>
                        <Banner
                          status="info"
                          title="Discord permissions still apply"
                          description="The bot role must be above the target member and hold the permission required for the selected action."
                        />
                      </VStack>
                    </Grid>
                  ) : null}
                  {view === 'audit' ? <AuditView dashboard={dashboard} /> : null}
                  {view === 'notice' ? (
                    <NoticeView
                      key={dashboard.server.id}
                      dashboard={dashboard}
                      csrfToken={auth.csrf_token}
                      onComplete={refreshDashboard}
                    />
                  ) : null}
                </VStack>
              ) : null}
            </VStack>
          </LayoutContent>
        }
      />
    </AppShell>
  );
}
