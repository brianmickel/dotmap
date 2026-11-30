// Types for the generated validators in contract-validate.js.
export interface ValidationError {
  instancePath: string;
  message?: string;
}
export interface Validator {
  (data: unknown): boolean;
  errors?: ValidationError[] | null;
}
export const validateIndex: Validator;
export const validateManifest: Validator;
