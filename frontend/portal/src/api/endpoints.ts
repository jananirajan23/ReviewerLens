import { request } from './client'
import type {
  FacultyScope, Feedback, Finding, ProjectDetail, ProjectFeedback, ProjectSummary,
  ReviewRun, Role, SubmissionAccepted, SubmissionSummary, Team, User, Workspace,
} from './types'

const get = <T>(path: string) => request<T>('GET', path)
const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body)
const patch = <T>(path: string, body: unknown) => request<T>('PATCH', path, body)
const del = (path: string) => request<void>('DELETE', path)

export type CheckKind = 'literature' | 'architecture'
export interface ProjectFields { title: string; department?: string; program?: string }

export const api = {
  workspace: () => get<Workspace>('/api/my/workspace'),
  createTeam: (name: string) => post<Team>('/api/teams', { name }),
  addMember: (teamId: string, email: string) => post<Team>(`/api/teams/${teamId}/members`, { email }),
  removeMember: (teamId: string, userId: string) => del(`/api/teams/${teamId}/members/${userId}`),

  createProject: (fields: ProjectFields) => post<ProjectDetail>('/api/projects', fields),
  updateProject: (id: string, fields: ProjectFields) => patch<ProjectDetail>(`/api/projects/${id}`, fields),
  projects: () => get<ProjectSummary[]>('/api/projects'),
  project: (id: string) => get<ProjectDetail>(`/api/projects/${id}`),
  submissions: (id: string) => get<SubmissionSummary[]>(`/api/projects/${id}/submissions`),
  feedback: (id: string) => get<ProjectFeedback[]>(`/api/projects/${id}/feedback`),
  check: (projectId: string, kind: CheckKind, file: File) => {
    const form = new FormData()
    form.append('kind', kind)
    form.append('file', file)
    return post<SubmissionAccepted>(`/api/projects/${projectId}/checks`, form)
  },

  run: (id: string) => get<ReviewRun>(`/api/review-runs/${id}`),
  retryRun: (id: string) => post<ReviewRun>(`/api/review-runs/${id}/retry`),
  findings: (runId: string) => get<Finding[]>(`/api/review-runs/${runId}/findings`),
  runFeedback: (runId: string) => get<Feedback[]>(`/api/review-runs/${runId}/feedback`),
  addRunFeedback: (runId: string, body: string) => post<Feedback>(`/api/review-runs/${runId}/feedback`, { body }),
  addFindingFeedback: (id: string, body: string) => post<Feedback>(`/api/findings/${id}/feedback`, { body }),
  setDismissed: (id: string, is_dismissed: boolean) => patch<Finding>(`/api/findings/${id}`, { is_dismissed }),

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
