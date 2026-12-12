// A model's file, fetched by its address when its drawing is asked for: never part of the page's code.
declare module "*.glb?url" {
  const url: string;
  export default url;
}
