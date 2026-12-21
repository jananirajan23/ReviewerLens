import { request } from './client'
import type {
  ActionStatus, CorrectiveAction, FacultyScope, Feedback, Finding, ProjectDetail, ProjectSummary,
  ReviewRun, Role, SubmissionAccepted, SubmissionSummary, Team, TimelineEvent, User, Workspace,
} from './types'

const get = <T>(path: string) => request<T>('GET', path)
const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body)
const patch = <T>(path: string, body: unknown) => request<T>('PATCH', path, body)
const del = (path: string) => request<void>('DELETE', path)

export interface ProjectFields { title: string; department?: string; program?: string }

export const api = {
  workspace: () => get<Workspace>('/api/my/workspace'),
  createTeam: (name: string) => post<Team>('/api/teams', { name }),
  addMember: (teamId: string, email: string) => post<Team>(`/api/teams/${teamId}/members`, { email }),
  removeMember: (teamId: string, userId: string) => del(`/api/teams/${teamId}/members/${userId}`),

  createProject: (fields: ProjectFields) => post<ProjectDetail>('/api/projects', fields),
  updateProject: (id: string, fields: ProjectFields) => patch<ProjectDetail>(`/api/projects/${id}`, fields),
  projects: (filters: { status?: string; stage?: string }) => {
    const query = new URLSearchParams(Object.entries(filters).filter((e): e is [string, string] => !!e[1])).toString()
    return get<ProjectSummary[]>(`/api/projects${query && `?${query}`}`)
  },
  project: (id: string) => get<ProjectDetail>(`/api/projects/${id}`),
  submissions: (id: string) => get<SubmissionSummary[]>(`/api/projects/${id}/submissions`),
  actions: (id: string) => get<CorrectiveAction[]>(`/api/projects/${id}/corrective-actions`),
  timeline: (id: string) => get<TimelineEvent[]>(`/api/projects/${id}/timeline`),
  advance: (id: string) => post<ProjectDetail>(`/api/projects/${id}/advance`),
  approve: (id: string) => post<ProjectDetail>(`/api/projects/${id}/approve`),

  submit: (form: FormData) => post<SubmissionAccepted>('/api/submissions', form),
  run: (id: string) => get<ReviewRun>(`/api/review-runs/${id}`),
  retryRun: (id: string) => post<ReviewRun>(`/api/review-runs/${id}/retry`),
  findings: (runId: string) => get<Finding[]>(`/api/review-runs/${runId}/findings`),
  runFeedback: (runId: string) => get<Feedback[]>(`/api/review-runs/${runId}/feedback`),
  addRunFeedback: (runId: string, body: string) => post<Feedback>(`/api/review-runs/${runId}/feedback`, { body }),
  addFindingFeedback: (id: string, body: string) => post<Feedback>(`/api/findings/${id}/feedback`, { body }),
  setDismissed: (id: string, is_dismissed: boolean) => patch<Finding>(`/api/findings/${id}`, { is_dismissed }),
  createAction: (findingId: string, body: { instruction: string; assigned_to: string; due_at?: string }) =>
    post<CorrectiveAction>(`/api/findings/${findingId}/corrective-actions`, body),
  moveAction: (id: string, body: { status: ActionStatus; resolution_submission_id?: string }) =>
    patch<CorrectiveAction>(`/api/corrective-actions/${id}`, body),

  users: () => get<User[]>('/api/admin/users'),
  createUser: (body: { email: string; display_name: string; role: Role; password: string }) =>
    post<User>('/api/admin/users', body),
  updateUser: (id: string, body: { is_active?: boolean; new_password?: string }) =>
    patch<User>(`/api/admin/users/${id}`, body),
  scopes: () => get<FacultyScope[]>('/api/admin/faculty-scopes'),
  createScope: (body: { faculty_id: string; department?: string; program?: string }) =>
    post<FacultyScope>('/api/admin/faculty-scopes', body),
  deleteScope: (id: string) => del(`/api/admin/faculty-scopes/${id}`),
}
