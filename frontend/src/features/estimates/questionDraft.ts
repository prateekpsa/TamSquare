import type { Confidentiality } from '../../api/types'

/** An unsent question, kept in sessionStorage so an accidental navigation or refresh does not lose it. */
export interface QuestionDraft {
  question: string
  confidentiality: Confidentiality
}

export const QUESTION_DRAFT_KEY = 'tamsquare.estimate-draft'

const LEVELS: readonly string[] = ['public', 'internal', 'confidential']

export function loadQuestionDraft(key = QUESTION_DRAFT_KEY): QuestionDraft | null {
  try {
    const raw = globalThis.sessionStorage?.getItem(key)
    if (!raw) return null
    const v = JSON.parse(raw) as Partial<QuestionDraft> | null
    if (!v || typeof v.question !== 'string' || !v.question.trim()) return null
    const confidentiality = LEVELS.includes(v.confidentiality ?? '') ? (v.confidentiality as Confidentiality) : 'internal'
    return { question: v.question, confidentiality }
  } catch {
    return null
  }
}

/** Saves the draft; an empty question removes it. Storage failures (private mode, quota) are ignored. */
export function saveQuestionDraft(draft: QuestionDraft, key = QUESTION_DRAFT_KEY): void {
  try {
    if (draft.question.trim()) globalThis.sessionStorage?.setItem(key, JSON.stringify(draft))
    else globalThis.sessionStorage?.removeItem(key)
  } catch {
    /* ignore */
  }
}

export function clearQuestionDraft(key = QUESTION_DRAFT_KEY): void {
  try {
    globalThis.sessionStorage?.removeItem(key)
  } catch {
    /* ignore */
  }
}
