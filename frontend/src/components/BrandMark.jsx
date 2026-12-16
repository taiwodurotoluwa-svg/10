export function BrandMark({ size = 22 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <polygon points="16,3 29,9.5 16,15.5 3,9.5" fill="#FAF8F4" />
      <path d="M9.5 6.25 L22.5 12.75" stroke="#0A5C36" strokeWidth="1.9" strokeLinecap="round" />
      <polygon points="3,11.5 15,17.5 15,29 3,23" fill="#DCEEE3" />
      <polygon points="17,17.5 29,11.5 29,23 17,29" fill="#F59E0B" />
    </svg>
  );
}
