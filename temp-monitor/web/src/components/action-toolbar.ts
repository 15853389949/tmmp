export interface ToolbarAction {
  key: string
  label: string
  variant?: 'primary' | 'danger'
  disabled?: boolean
}
