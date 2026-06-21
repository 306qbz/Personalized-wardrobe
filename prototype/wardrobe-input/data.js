// Shared mock data + helper for the clothing-input UI prototype.
// Stands in for a real CV pipeline + wardrobe writeback. Throwaway.

window.PROTOTYPE_DATA = {
  // Inline SVG placeholder for "the photo the user just took"
  photoSvg: `
    <svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" class="w-full h-full">
      <rect width="300" height="400" fill="#f4f4f5"/>
      <!-- T-shirt silhouette -->
      <path d="M75 110 L120 80 Q150 70 180 80 L225 110 L210 150 L185 135 L185 320 L115 320 L115 135 L90 150 Z"
            fill="#ffffff" stroke="#d4d4d8" stroke-width="2"/>
      <path d="M120 80 Q150 100 180 80" fill="none" stroke="#d4d4d8" stroke-width="2"/>
      <text x="150" y="370" text-anchor="middle" font-family="ui-sans-serif,system-ui"
            font-size="14" fill="#a1a1aa">photo placeholder</text>
    </svg>
  `,
  // What the CV "guessed" from the photo
  cvGuess: {
    category: "上装",
    color: { primary: "白", secondary: null },
    seasons: ["春", "夏"],
    thickness: 1,
    tags: ["休闲", "极简"],
  },
};
