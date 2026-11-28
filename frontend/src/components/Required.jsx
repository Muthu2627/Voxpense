// Star shown next to the label of a mandatory field. Hidden from screen
// readers, which are told through aria-required on the field itself.
export default function Required() {
  return (
    <span className="req" aria-hidden="true">
      *
    </span>
  );
}
